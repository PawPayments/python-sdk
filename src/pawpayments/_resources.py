"""Route specifications shared between the sync and async clients.

Each resource method builds a ``RequestSpec`` describing how to call the
HTTP API. The two transport implementations (`_client.PawPayments` and
`_async_client.AsyncPawPayments`) wire the spec into their respective
HTTP libraries so we don't repeat URL/query/body wiring twice.
"""
from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from typing import Any, Iterable, Mapping, Optional
from urllib.parse import quote


@dataclass
class RequestSpec:
    method: str
    path: str
    query: dict[str, Any] = field(default_factory=dict)
    body: Optional[Any] = None
    uniq_id: Optional[str] = None
    paginated: bool = False


def _drop_none(d: Mapping[str, Any]) -> dict[str, Any]:
    return {k: v for k, v in d.items() if v is not None}


def _segment(value: Any) -> str:
    """Encode an ID as one path segment, so ``/``, ``..`` or ``?`` stay inside it.

    Dots are not encoded, and HTTP clients resolve a ``.`` or ``..`` segment
    to another path, so an ID made only of those is refused.
    """
    text = str(value)
    if text in ("", ".", ".."):
        raise ValueError(f"invalid id: {text!r}")
    return quote(text, safe="")


def _join(value: Any) -> Any:
    if isinstance(value, (list, tuple, set)) and not isinstance(value, str):
        return ",".join(str(v) for v in value)
    return value


def assets_list() -> RequestSpec:
    return RequestSpec("GET", "/api/v2/assets")


def rates_get(*, base: str = "USD", assets: Optional[Iterable[str] | str] = None) -> RequestSpec:
    return RequestSpec(
        "GET",
        "/api/v2/rates",
        query=_drop_none({"base": base, "assets": _join(assets) if assets else None}),
    )


def balance_get() -> RequestSpec:
    return RequestSpec("GET", "/api/v2/balance")


def invoices_create(params: Mapping[str, Any]) -> RequestSpec:
    return RequestSpec("POST", "/api/v2/invoices", body=dict(params))


def invoices_get(order_id: str) -> RequestSpec:
    return RequestSpec("GET", f"/api/v2/invoices/{_segment(order_id)}")


def invoices_list(**params: Any) -> RequestSpec:
    if "order_ids" in params:
        params["order_ids"] = _join(params["order_ids"])
    return RequestSpec("GET", "/api/v2/invoices", query=_drop_none(params), paginated=True)


def invoices_notify(order_id: str) -> RequestSpec:
    return RequestSpec("POST", f"/api/v2/invoices/{_segment(order_id)}/notify")


def invoices_quote(**params: Any) -> RequestSpec:
    if "assets" in params:
        params["assets"] = _join(params["assets"])
    return RequestSpec("GET", "/api/v2/invoices/quote", query=_drop_none(params))


def invoices_refund(order_id: str, refund_address: Optional[str] = None) -> RequestSpec:
    body = {"refund_address": refund_address} if refund_address else {}
    return RequestSpec("POST", f"/api/v2/invoices/{_segment(order_id)}/refund", body=body)


def invoices_simulate(order_id: str, params: Mapping[str, Any]) -> RequestSpec:
    return RequestSpec("POST", f"/api/v2/invoices/{_segment(order_id)}/simulate", body=_drop_none(params))


def payouts_create(params: Mapping[str, Any], uniq_id: Optional[str] = None) -> RequestSpec:
    return RequestSpec(
        "POST",
        "/api/v2/payouts",
        body=dict(params),
        uniq_id=uniq_id or str(uuid.uuid4()),
    )


def payouts_batch(items: list[Mapping[str, Any]], uniq_id: Optional[str] = None) -> RequestSpec:
    return RequestSpec(
        "POST",
        "/api/v2/payouts/batch",
        body={"items": [dict(i) for i in items]},
        uniq_id=uniq_id or str(uuid.uuid4()),
    )


def payouts_get(payout_id: str) -> RequestSpec:
    return RequestSpec("GET", f"/api/v2/payouts/{_segment(payout_id)}")


def payouts_quote(**params: Any) -> RequestSpec:
    return RequestSpec("GET", "/api/v2/payouts/quote", query=_drop_none(params))


def payouts_list(**params: Any) -> RequestSpec:
    if "order_ids" in params:
        params["order_ids"] = _join(params["order_ids"])
    return RequestSpec("GET", "/api/v2/payouts", query=_drop_none(params), paginated=True)


def ledger_list(**params: Any) -> RequestSpec:
    return RequestSpec("GET", "/api/v2/ledger", query=_drop_none(params), paginated=True)


def notifications_list(**params: Any) -> RequestSpec:
    return RequestSpec("GET", "/api/v2/notifications", query=_drop_none(params), paginated=True)


def notifications_test(url: Optional[str] = None) -> RequestSpec:
    return RequestSpec("POST", "/api/v2/notifications/test", body={"url": url} if url else {})


def permanent_create(params: Mapping[str, Any]) -> RequestSpec:
    return RequestSpec("POST", "/api/v2/permanent", body=dict(params))


def permanent_get(address_id: str) -> RequestSpec:
    return RequestSpec("GET", f"/api/v2/permanent/{_segment(address_id)}")


def permanent_list(**params: Any) -> RequestSpec:
    return RequestSpec("GET", "/api/v2/permanent", query=_drop_none(params), paginated=True)


def permanent_deactivate(address_id: str) -> RequestSpec:
    return RequestSpec("DELETE", f"/api/v2/permanent/{_segment(address_id)}")
