# PawPayments — Python SDK

Official Python SDK for the [PawPayments](https://pawpayments.com) Native V2 API.
Ships both a synchronous client (`PawPayments`, built on `requests`) and an
asynchronous one (`AsyncPawPayments`, built on `httpx`).

## Install

```bash
pip install pawpayments
```

Requires Python **3.9+**.

## Quickstart (sync)

```python
from pawpayments import PawPayments

paw = PawPayments(api_key="…")

invoice = paw.invoices.create(
    amount=25,
    fiat_currency="USD",
    billing_type="STATIC",
    asset="usdt_tron",
    description="Pro plan, 1 month",
    notify_url="https://example.com/paw/webhook",
)
print(invoice["payment_url"])
```

## Quickstart (async)

```python
import asyncio
from pawpayments import AsyncPawPayments


async def main():
    async with AsyncPawPayments(api_key="…") as paw:
        invoice = await paw.invoices.create(
            amount=25,
            fiat_currency="USD",
            billing_type="STATIC",
            asset="usdt_tron",
        )
        print(invoice["payment_url"])


asyncio.run(main())
```

## Resources

| Group | Methods |
|-------|---------|
| `paw.assets` | `list()` |
| `paw.rates` | `get(base=, assets=)` |
| `paw.balance` | `get()` |
| `paw.invoices` | `create(**)`, `get(id)`, `list(**)`, `notify(id)`, `quote(**)`, `refund(id, refund_address=)`, `simulate(id, **)` (sandbox keys) |
| `paw.payouts` | `create(**, uniq_id=)`, `get(id)`, `list(**)`, `batch(items, uniq_id=)`, `quote(**)` |
| `paw.ledger` | `list(type=, ...)` |
| `paw.notifications` | `list(**)`, `test(url=)` |
| `paw.permanent` | `create(**)`, `get(id)`, `list(**)`, `deactivate(id)` |

`payouts.create` and `payouts.batch` send `uniq_id` (a UUIDv4) as the
`x-uniq-id` header, the payout's idempotency key; when omitted the SDK generates
one with `uuid.uuid4()`. The same key with the same request returns the first
answer again instead of paying twice. So generate the key yourself, keep it with
the payout, and after a timeout or a network error send the request again with
the **same** key: a new key is a new payout. The same key with a different
request, or while the first one is still running, is refused with 409
`DUPLICATE`; a refused payout (400 `PAYOUT_FAILED`) frees the key. Re-sending a
batch with its key never pays an item twice. How long a key is kept:
[Authentication](https://docs.pawpayments.com/authentication#payouts-and-ip-allowlists).
Payout requests use `address`. Invoice responses expose `address_to` and may
include `address_from`.

Each payout (and each batch item) accepts an optional `fee_bearer`,
`"merchant"` or `"client"`: who pays the network fee. When it is omitted the
API's default applies; see
[Who pays: `fee_bearer`](https://docs.pawpayments.com/payouts#who-pays-fee_bearer).
`paw.payouts.quote(...)` shows what a payout would cost before you create it.

```python
import uuid

uniq_id = str(uuid.uuid4())  # stored with the payout, reused on retry
paw.payouts.create(
    address="T…",
    amount=50,
    fiat_currency="USD",
    asset="usdt_tron",
    fee_bearer="client",
    uniq_id=uniq_id,
)
```

## Webhook verification

```python
from flask import Flask, request, abort
from pawpayments import Webhook

app = Flask(__name__)


@app.post("/paw/webhook")
def webhook():
    raw = request.get_data()
    sig = request.headers.get(Webhook.SIGNATURE_HEADER, "")  # X-Paw-Signature
    if not Webhook.verify_raw_body(raw, sig, API_KEY):
        abort(401)
    payload = Webhook.parse_payload(raw)
    # …handle the invoice update…
    return "", 200
```

Verification always fails (returns `False`, never raises) for an empty API key
or a header that is not exactly 64 hex characters, so an unconfigured
integration never accepts a webhook.

Before settling an order on a `success` / `paid_over` webhook, check that it
pays that order: `Webhook.covers_amount(payload, order_currency, order_total)`
requires the order's currency and an invoice issued (`initial_fiat_amount`) for
at least the order total, give or take a cent. Whether enough arrived is the
gateway's call — it sends `success` only within the underpay tolerance you
configured — so a slightly short `fiat_amount` still settles the order, while a
webhook for some other, cheaper invoice whose `extra` names it never does.

Amounts are JSON numbers, `Decimal`s or plain decimal text (`"100.00"`), compared
in whole cents rounded half up from their decimal form (1.005 is 101 cents, never the
binary 1.00499…); hex, exponents, separators, negative amounts and amounts of
10^15 or more are refused. The PHP and Node SDKs follow the same rule, pinned
by shared test vectors.

## Errors

```python
from pawpayments import PawPaymentsApiError

try:
    paw.invoices.create(...)
except PawPaymentsApiError as exc:
    print(exc.code, exc.http_status, str(exc), exc.details)
```

## Testing

- `pytest tests/test_webhook.py tests/test_transport.py` — webhook and transport unit tests (no network),
  including the webhook vectors the PHP and Node SDKs share (`tests/webhook-vectors.json`).
- `PAW_API_KEY=… pytest tests/test_live.py tests/test_negative.py` — live happy-path + negative-case suites against `https://api.pawpayments.com`. Tests skip when `PAW_API_KEY` is absent.

## License

MIT
