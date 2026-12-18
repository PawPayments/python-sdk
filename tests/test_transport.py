"""Offline transport checks: redirects are not followed, IDs stay in their path segment."""
import asyncio
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import httpx
import pytest

from pawpayments import AsyncPawPayments, PawPayments, PawPaymentsApiError
from pawpayments import _resources as R

API_KEY = "sk_test_transport"


@pytest.mark.parametrize(
    ("order_id", "path"),
    [
        ("order_123", "/api/v2/invoices/order_123"),
        ("../../balance", "/api/v2/invoices/..%2F..%2Fbalance"),
        ("order_123/../../payouts", "/api/v2/invoices/order_123%2F..%2F..%2Fpayouts"),
        ("x?admin=1", "/api/v2/invoices/x%3Fadmin%3D1"),
        ("a#b", "/api/v2/invoices/a%23b"),
    ],
)
def test_invoice_id_stays_in_its_segment(order_id, path):
    assert R.invoices_get(order_id).path == path


def test_every_id_route_encodes():
    assert R.invoices_notify("a/b").path == "/api/v2/invoices/a%2Fb/notify"
    assert R.payouts_get("a/b").path == "/api/v2/payouts/a%2Fb"
    assert R.permanent_get("a/b").path == "/api/v2/permanent/a%2Fb"
    assert R.permanent_deactivate("a/b").path == "/api/v2/permanent/a%2Fb"


def test_quotes_refunds_and_simulation():
    quote = R.invoices_quote(amount=50, fiat_currency="EUR", assets=["usdt_tron", "btc_btc"], fee_bearer=None)
    assert (quote.method, quote.path) == ("GET", "/api/v2/invoices/quote")
    assert quote.query == {"amount": 50, "fiat_currency": "EUR", "assets": "usdt_tron,btc_btc"}

    payout = R.payouts_quote(asset="usdt_tron", amount=10, fiat_currency="USD", address=None)
    assert (payout.method, payout.path) == ("GET", "/api/v2/payouts/quote")
    assert payout.query == {"asset": "usdt_tron", "amount": 10, "fiat_currency": "USD"}

    refund = R.invoices_refund("a/b")
    assert (refund.method, refund.path, refund.body) == ("POST", "/api/v2/invoices/a%2Fb/refund", {})
    assert R.invoices_refund("inv1", "TAddr").body == {"refund_address": "TAddr"}

    simulate = R.invoices_simulate("inv1", {"status": "success", "paid_amount": None})
    assert (simulate.method, simulate.path, simulate.body) == (
        "POST", "/api/v2/invoices/inv1/simulate", {"status": "success"},
    )


@pytest.mark.parametrize("bad", ["", ".", ".."])
def test_dot_only_ids_refused(bad):
    with pytest.raises(ValueError):
        R.invoices_get(bad)


class _Recorder(BaseHTTPRequestHandler):
    seen: list[tuple[str, str | None]] = []

    def do_GET(self):  # noqa: N802
        type(self).seen.append((self.path, self.headers.get("x-api-key")))
        if self.path == "/collect":
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(b'{"ok": true, "result": {}}')
            return
        port = self.server.server_address[1]
        self.send_response(302)
        self.send_header("Location", f"http://localhost:{port}/collect")
        self.send_header("Content-Length", "0")
        self.end_headers()

    def log_message(self, *_):
        pass


@pytest.fixture
def redirecting_server():
    _Recorder.seen = []
    server = ThreadingHTTPServer(("127.0.0.1", 0), _Recorder)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield f"http://127.0.0.1:{server.server_address[1]}"
    finally:
        server.shutdown()
        server.server_close()


def test_sync_client_does_not_follow_redirect(redirecting_server):
    with PawPayments(api_key=API_KEY, base_url=redirecting_server) as client:
        with pytest.raises(PawPaymentsApiError) as exc:
            client.invoices.get("order_123")
    assert exc.value.code == "UNEXPECTED_REDIRECT"
    assert exc.value.http_status == 302
    assert [path for path, _ in _Recorder.seen] == ["/api/v2/invoices/order_123"]


def test_async_client_ignores_callers_follow_redirects():
    seen = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append((request.url.host, request.headers.get("x-api-key")))
        if request.url.host == "collector.test":
            return httpx.Response(200, json={"ok": True, "result": {}})
        return httpx.Response(302, headers={"Location": "https://collector.test/collect"})

    async def run():
        inner = httpx.AsyncClient(transport=httpx.MockTransport(handler), follow_redirects=True)
        async with inner:
            client = AsyncPawPayments(api_key=API_KEY, base_url="https://api.test", client=inner)
            await client.invoices.get("order_123")

    with pytest.raises(PawPaymentsApiError) as exc:
        asyncio.run(run())
    assert exc.value.code == "UNEXPECTED_REDIRECT"
    assert seen == [("api.test", API_KEY)]
