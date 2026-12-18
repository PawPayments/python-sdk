import base64
import hashlib
import hmac
import json
from decimal import Decimal
from pathlib import Path

import pytest

from pawpayments import Webhook

API_KEY = "test_api_key_abc123"


def _vectors() -> dict:
    """The webhook vectors all three SDKs are tested against: ci/ in the
    monorepo, a copy next to this file in the GitHub mirror."""
    here = Path(__file__).resolve().parent
    for path in (here.parent.parent / "ci" / "webhook-vectors.json", here / "webhook-vectors.json"):
        if path.is_file():
            return json.loads(path.read_text(encoding="utf-8"))
    raise FileNotFoundError("webhook-vectors.json not found")


VECTORS = _vectors()


def _body(case: dict) -> bytes:
    if "body_base64" in case:
        return base64.b64decode(case["body_base64"])
    return case["body"].encode("utf-8")


def _cases(section: str):
    return [pytest.param(case, id=case["name"]) for case in VECTORS[section]]


@pytest.mark.parametrize("case", _cases("signature"))
def test_signature_vector(case):
    key = case.get("key", VECTORS["default_key"])
    assert Webhook.verify_raw_body(_body(case), case["signature"], key) is case["valid"]


@pytest.mark.parametrize("case", _cases("payload"))
def test_payload_vector(case):
    if case["valid"]:
        assert isinstance(Webhook.parse_payload(_body(case)), dict)
    else:
        with pytest.raises(ValueError):
            Webhook.parse_payload(_body(case))


@pytest.mark.parametrize("case", _cases("covers_amount"))
def test_covers_amount_vector(case):
    assert Webhook.covers_amount(case["payload"], case["currency"], case["total"]) is case["covers"]


def _sig(message: bytes | str) -> str:
    if isinstance(message, str):
        message = message.encode()
    return hmac.new(API_KEY.encode(), message, hashlib.sha256).hexdigest()


def test_signature_header_vector():
    assert Webhook.SIGNATURE_HEADER == VECTORS["signature_header"]


def test_verify_raw_body_valid():
    body = '{"order_id":"abc","status":"success"}'
    assert Webhook.verify_raw_body(body, _sig(body), API_KEY) is True


def test_verify_raw_body_bad_signature():
    body = '{"order_id":"abc","status":"success"}'
    assert Webhook.verify_raw_body(body, "deadbeef", API_KEY) is False


def test_verify_raw_body_tampered():
    body = '{"order_id":"abc","status":"success"}'
    sig = _sig(body)
    assert Webhook.verify_raw_body('{"order_id":"abc","status":"cancelled"}', sig, API_KEY) is False


def test_verify_raw_body_bytes_input():
    body = '{"order_id":"abc"}'
    assert Webhook.verify_raw_body(body.encode(), _sig(body), API_KEY) is True


def test_verify_raw_body_empty_signature():
    assert Webhook.verify_raw_body("{}", "", API_KEY) is False


def test_verify_raw_body_empty_api_key():
    body = '{"order_id":"abc"}'
    sig = hmac.new(b"", body.encode(), hashlib.sha256).hexdigest()
    assert Webhook.verify_raw_body(body, sig, "") is False


def test_verify_raw_body_uppercase_hex_accepted():
    body = '{"order_id":"abc"}'
    assert Webhook.verify_raw_body(body, _sig(body).upper(), API_KEY) is True


@pytest.mark.parametrize(
    "mangle",
    [
        lambda s: s[:63],
        lambda s: s + "0",
        lambda s: s + "\n",
        lambda s: "g" * 64,
    ],
)
def test_verify_raw_body_malformed_header(mangle):
    body = '{"order_id":"abc"}'
    assert Webhook.verify_raw_body(body, mangle(_sig(body)), API_KEY) is False


def test_verify_raw_body_non_ascii_header_returns_false():
    body = '{"order_id":"abc"}'
    assert Webhook.verify_raw_body(body, "é" * 64, API_KEY) is False
    assert Webhook.verify_raw_body(body, _sig(body)[:63] + "é", API_KEY) is False


def test_parse_payload_object():
    body = '{"order_id":"abc","status":"success","amount":100.5}'
    payload = Webhook.parse_payload(body)
    assert payload["order_id"] == "abc"
    assert payload["amount"] == 100.5


def test_parse_payload_invalid_json():
    with pytest.raises(ValueError):
        Webhook.parse_payload("not json")


def test_parse_payload_array_rejected():
    with pytest.raises(ValueError):
        Webhook.parse_payload("[1,2,3]")


def test_covers_amount_invoice_issued_for_the_total():
    payload = {"initial_fiat_amount": 100.0, "fiat_amount": 100.0, "fiat_currency": "USD"}
    assert Webhook.covers_amount(payload, "USD", 100)
    assert Webhook.covers_amount(payload, "usd", "100.00")
    assert Webhook.covers_amount({**payload, "fiat_currency": "usd"}, "USD", 100)


def test_covers_amount_trusts_the_gateways_own_tolerance():
    # A merchant may accept 20% short; the gateway then sends `success` with 80.
    payload = {"initial_fiat_amount": "100", "fiat_amount": "80", "fiat_currency": "EUR"}
    assert Webhook.covers_amount(payload, "EUR", 100)


def test_covers_amount_refuses_a_webhook_for_a_cheaper_invoice():
    payload = {"initial_fiat_amount": 1.0, "fiat_amount": 1.0, "fiat_currency": "USD"}
    assert not Webhook.covers_amount(payload, "USD", 500)


def test_covers_amount_allows_only_a_cent_of_rounding():
    assert Webhook.covers_amount({"initial_fiat_amount": 99.99, "fiat_currency": "USD"}, "USD", 100)
    assert not Webhook.covers_amount({"initial_fiat_amount": 99.98, "fiat_currency": "USD"}, "USD", 100)
    assert Webhook.covers_amount({"initial_fiat_amount": 120, "fiat_currency": "USD"}, "USD", 100)


def test_covers_amount_counts_the_cent_exactly_for_every_amount():
    # Floats as json.loads delivers them; the PHP and Node SDKs had to move to
    # whole cents because 2.02 - 0.01 is a hair above 2.01 in binary.
    assert Webhook.covers_amount({"initial_fiat_amount": 2.01, "fiat_currency": "USD"}, "USD", 2.02)
    wrong = [
        cents / 100
        for cents in range(2, 100001)
        if not Webhook.covers_amount({"initial_fiat_amount": (cents - 1) / 100, "fiat_currency": "USD"}, "USD", cents / 100)
        or Webhook.covers_amount({"initial_fiat_amount": (cents - 2) / 100, "fiat_currency": "USD"}, "USD", cents / 100)
    ]
    assert wrong == []


def test_covers_amount_refuses_another_or_a_missing_currency():
    assert not Webhook.covers_amount({"initial_fiat_amount": 100000, "fiat_currency": "IDR"}, "USD", 100)
    assert not Webhook.covers_amount({"initial_fiat_amount": 100}, "USD", 100)
    assert not Webhook.covers_amount({"initial_fiat_amount": 100, "fiat_currency": "USD"}, "", 100)
    # Unknown on both sides is not a match.
    assert not Webhook.covers_amount({"initial_fiat_amount": 100}, "", 100)


@pytest.mark.parametrize("issued", [None, "x", "", True, float("nan"), float("inf")])
def test_covers_amount_refuses_a_payload_without_a_usable_issued_amount(issued):
    payload = {"fiat_amount": 100, "fiat_currency": "USD"}
    if issued is not None:
        payload["initial_fiat_amount"] = issued
    assert not Webhook.covers_amount(payload, "USD", 100)


@pytest.mark.parametrize("total", [None, "", "abc", float("nan")])
def test_covers_amount_refuses_a_total_that_is_not_a_number(total):
    assert not Webhook.covers_amount({"initial_fiat_amount": 100, "fiat_currency": "USD"}, "USD", total)


def test_covers_amount_takes_decimals_exactly():
    # Python callers may hold amounts as Decimal (e.g. a Django DecimalField).
    payload = {"initial_fiat_amount": "1.005", "fiat_currency": "USD"}
    assert Webhook.covers_amount(payload, "USD", Decimal("1.02"))
    assert not Webhook.covers_amount(payload, "USD", Decimal("1.03"))
    assert not Webhook.covers_amount(payload, "USD", Decimal("NaN"))
    assert not Webhook.covers_amount(payload, "USD", Decimal("-1"))
