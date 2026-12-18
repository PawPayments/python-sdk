from __future__ import annotations

import hashlib
import hmac
import json
import re
from decimal import ROUND_HALF_UP, Decimal
from typing import Any, Mapping, Optional, Union

_BodyT = Union[str, bytes, bytearray, memoryview]

# Hex-encoded HMAC-SHA256 digest, exactly as the gateway sends it.
_SIGNATURE_RE = re.compile(r"[0-9a-fA-F]{64}")


def _to_bytes(body: _BodyT) -> bytes:
    if isinstance(body, (bytes, bytearray, memoryview)):
        return bytes(body)
    return body.encode("utf-8")


# Text an amount may be written as: an optional sign, digits 0-9, an optional
# fraction. Exponents, hex, separators and other digits are not amounts.
_AMOUNT_TEXT = re.compile(r"[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)")
_ASCII_WHITESPACE = " \t\n\r\f\v"
_AMOUNT_LIMIT = Decimal(10) ** 15
_CENT = Decimal("0.01")


def _cents(value: Any) -> Optional[int]:
    """A webhook or order amount in whole cents, or None when it is not one.

    The rule every SDK follows (ci/webhook-vectors.json in the SDK monorepo):
    a JSON number is read in its shortest round-trip decimal form (``repr``:
    1.005 is 1.005, not the binary 1.00499999999999989...), text must hold a
    plain decimal (``12``, ``12.50``, ``.5``, ``+3``; ASCII whitespace around it
    ignored), negative amounts and amounts of 10^15 or more are refused, and
    cents round half up from the decimal form (1.005 is 101 cents).
    """
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, Decimal)):
        number = Decimal(value)
    elif isinstance(value, float):
        number = Decimal(repr(value))
    elif isinstance(value, str):
        text = value.strip(_ASCII_WHITESPACE)
        if not _AMOUNT_TEXT.fullmatch(text):
            return None
        number = Decimal(text)
    else:
        return None
    if not number.is_finite() or number < 0 or number >= _AMOUNT_LIMIT:
        return None
    # quantize rounds the exact value; the result has at most 17 digits.
    return int(number.quantize(_CENT, rounding=ROUND_HALF_UP).scaleb(2))


def _refuse_constant(name: str) -> Any:
    # json.loads takes NaN and Infinity, which are not JSON (the PHP and Node
    # SDKs refuse them).
    raise ValueError(f"{name} is not JSON")


class Webhook:
    #: The request header that carries a webhook's signature (see verify_raw_body).
    SIGNATURE_HEADER = "X-Paw-Signature"

    @staticmethod
    def verify_raw_body(raw_body: _BodyT, header_signature: str, api_key: str) -> bool:
        # An empty key makes the HMAC computable by anyone. The format check also
        # keeps non-ASCII input away from compare_digest, which raises on it.
        if (
            not api_key
            or not isinstance(header_signature, str)
            or not _SIGNATURE_RE.fullmatch(header_signature)
        ):
            return False
        expected = hmac.new(api_key.encode("utf-8"), _to_bytes(raw_body), hashlib.sha256).hexdigest()
        return hmac.compare_digest(expected, header_signature.lower())

    @staticmethod
    def parse_payload(raw_body: _BodyT) -> dict[str, Any]:
        try:
            data = json.loads(_to_bytes(raw_body).decode("utf-8"), parse_constant=_refuse_constant)
        except ValueError as exc:  # UnicodeDecodeError and JSONDecodeError are ValueErrors
            raise ValueError("Invalid webhook payload: not valid JSON") from exc
        if not isinstance(data, dict):
            raise ValueError("Invalid webhook payload: not valid JSON")
        return data

    @staticmethod
    def covers_amount(payload: Mapping[str, Any], currency: str, total: Any) -> bool:
        """Whether a paid (``success`` / ``paid_over``) webhook pays an amount
        you are about to settle, e.g. an order total.

        The gateway has already judged the payment against its own invoice: it
        sends ``success`` only when what arrived is within that invoice's
        underpay tolerance — whichever one the merchant configured, which the
        webhook does not carry — and ``paid_over`` when more arrived. What is
        left is to check that the invoice is for this amount: it was issued
        (``initial_fiat_amount``) for at least ``total``, in ``currency``, give
        or take a cent of rounding. So a genuine webhook for a cheaper invoice —
        one made with a stolen API key and an ``extra`` naming this order, say —
        never settles it.

        Every paid webhook the gateway sends carries ``initial_fiat_amount``; a
        payload without it is refused. Amounts are JSON numbers or plain
        decimal text (``"100.00"``), compared in whole cents rounded half up
        (1.005 is 101 cents); hex, exponents, negative amounts and anything
        else are refused, exactly as in the PHP and Node SDKs.
        """
        paid_currency = payload.get("fiat_currency")
        if not isinstance(paid_currency, str) or not paid_currency:
            return False
        if paid_currency.upper() != str(currency or "").upper():
            return False
        issued = _cents(payload.get("initial_fiat_amount"))
        expected = _cents(total)
        if issued is None or expected is None:
            return False
        # One cent absorbs rounding of the fiat amounts on either side.
        return issued >= expected - 1
