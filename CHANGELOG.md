# Changelog

The section of each version is the text of its GitHub Release.

## 2.2.0 — 2026-12-18

### Behaviour changes

- `Webhook.covers_amount()` takes plain decimal amounts only: an `int`, a `float`, a `Decimal` or text such as `"100"` or `"100.50"`. Exponents (`"1e2"` counted as 100), underscores (`"1_000"`), non-ASCII digits, negative amounts and amounts of 10^15 or more are refused now, so the check returns False. `fiat_currency` must be a string. Cents still round half up from the decimal form (1.005 is 101 cents); the PHP and Node SDKs now follow the same rule.
- `Webhook.parse_payload()` raises `ValueError` for `NaN`, `Infinity` and `-Infinity` in the body, which are not JSON.

### New

- `invoices.quote()`, `invoices.refund()`, `invoices.simulate()` and `payouts.quote()` (sync and async): the invoice and payout quotes, the refund of a `high_risk` payment and the sandbox simulation.
- `Webhook.SIGNATURE_HEADER` (`"X-Paw-Signature"`).

### Documentation

- `fee_bearer` of a payout: when omitted, the API's default applies, which is `client`; the docstrings and the README said `"merchant"`.
- `uniq_id`: the same key with the same request returns the first answer, so retry a payout with the same key; the README said a repeated key was refused, which made a retry with a new key pay twice.

## 2.1.2 — 2026-12-15

- Requests never follow a redirect, also through an `httpx.AsyncClient` of your own that would, so the `x-api-key` header never reaches another host; a 3xx answer raises `PawPaymentsApiError` with the code `UNEXPECTED_REDIRECT`.
- Ids (`order_id`, `payout_id`, `address_id`) are percent-encoded as one path segment, so a `/`, `?` or `..` in an id stays inside it; an empty id, `.` or `..` raises `ValueError` before any request.

## 2.1.1 — 2026-10-11

- `Webhook.covers_amount()` rounds both amounts to whole cents (half up) before allowing one cent of difference, the rule of the PHP and Node SDKs.

## 2.1.0 — 2026-10-10

- New `Webhook.covers_amount(payload, currency, total)`: whether a paid webhook settles an amount, such as an order total. It needs the same currency and an invoice issued (`initial_fiat_amount`) for at least the total, give or take a cent; a payload without `initial_fiat_amount` is refused. Whether enough arrived is the gateway's call: it sends `success` only within the underpay tolerance you configured.
- `Webhook.verify_raw_body()` returns False for an empty API key, for a signature header that is not exactly 64 hex characters, and for a header that is not an ASCII string (it used to raise `TypeError`).

## 2.0.1 — 2026-06-02

- `payouts.create()` and `payouts.batch()` document `fee_bearer` (`"merchant"` or `"client"`), passed to the API like every parameter.

## 2.0.0-p1 — 2026-05-21

- `SDK_VERSION` and `__version__` are exported, and the `User-Agent` reports the SDK version (it said 0.1.0). On PyPI this release is 2.0.0.post1.

## 2.0.0 — 2026-05-18

- First release for the PawPayments Native V2 API: a synchronous client (`PawPayments`, on `requests`) and an asynchronous one (`AsyncPawPayments`, on `httpx`) for assets, rates, balance, invoices, payouts (with idempotency keys), ledger, notifications and permanent addresses; webhook signature verification (`Webhook.verify_raw_body()`, `Webhook.parse_payload()`); API errors as `PawPaymentsApiError`.
