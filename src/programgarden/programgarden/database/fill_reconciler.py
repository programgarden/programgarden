
from __future__ import annotations

import logging
from dataclasses import dataclass, field
from typing import Any, Awaitable, Callable, Dict, List, Optional

logger = logging.getLogger(__name__)

ACCOUNT_UNAVAILABLE: Optional[Dict[str, Any]] = None

_QTY_EPSILON = 1e-6


@dataclass
class ReconcileReport:

    checked_orders: int = 0
    recorded_fills: int = 0
    still_unfilled: int = 0
    mismatched_symbol: int = 0
    phantom_positions: int = 0
    phantom_quantity: float = 0.0
    skipped_no_account: bool = False
    errors: List[str] = field(default_factory=list)

    def as_dict(self) -> Dict[str, Any]:
        return {
            "checked_orders": self.checked_orders,
            "recorded_fills": self.recorded_fills,
            "still_unfilled": self.still_unfilled,
            "mismatched_symbol": self.mismatched_symbol,
            "phantom_positions": self.phantom_positions,
            "phantom_quantity": self.phantom_quantity,
            "skipped_no_account": self.skipped_no_account,
            "errors": list(self.errors),
        }


def _normalize(symbol: str) -> str:
    return str(symbol or "").strip().upper()


def _account_avg_price(account_positions: Dict[str, Any], symbol: str) -> Optional[float]:
    pos = account_positions.get(symbol)
    if not isinstance(pos, dict):
        return None
    raw = pos.get("avg_price")
    if raw is None:
        return None
    try:
        value = float(raw)
    except (TypeError, ValueError):
        return None
    return value if value > 0 else None


def _account_quantities(account_positions: Dict[str, Any]) -> Dict[str, float]:
    out: Dict[str, float] = {}
    for symbol, pos in account_positions.items():
        if not isinstance(pos, dict):
            continue
        try:
            out[symbol] = float(pos.get("quantity") or 0)
        except (TypeError, ValueError):
            out[symbol] = 0.0
    return out


async def reconcile_workflow_fills(
    tracker: Any,
    *,
    fetch_fills_by_date: Callable[[str], Awaitable[Dict[str, Dict[str, Any]]]],
    account_positions: Optional[Dict[str, Any]],
    min_age_seconds: float = 60.0,
    limit: int = 50,
    record_phantom: bool = True,
) -> ReconcileReport:
    report = ReconcileReport()

    try:
        pending = tracker.get_unconfirmed_workflow_orders(
            min_age_seconds=min_age_seconds, limit=limit
        )
    except Exception as exc:
        report.errors.append(f"unconfirmed_query_failed: {exc}")
        pending = []

    report.checked_orders = len(pending)

    by_date: Dict[str, List[Dict[str, Any]]] = {}
    for order in pending:
        by_date.setdefault(str(order.get("order_date") or ""), []).append(order)

    for order_date, orders in by_date.items():
        if not order_date:
            report.errors.append("order_without_date_skipped")
            continue
        try:
            fills = await fetch_fills_by_date(order_date)
        except Exception as exc:
            report.errors.append(f"fill_query_failed[{order_date}]: {exc}")
            continue
        if not isinstance(fills, dict):
            report.errors.append(f"fill_query_bad_shape[{order_date}]")
            continue

        normalized = {str(k).lstrip("0") or str(k): v for k, v in fills.items()}

        for order in orders:
            order_no = str(order.get("order_no") or "")
            hit = fills.get(order_no) or normalized.get(order_no.lstrip("0") or order_no)
            if not hit:
                report.still_unfilled += 1
                continue
            try:
                filled_qty = float(hit.get("filled_qty") or 0)
                fill_price = float(hit.get("avg_price") or 0)
            except (TypeError, ValueError):
                report.errors.append(f"fill_row_unparsable[{order_no}]")
                continue
            if filled_qty <= 0 or fill_price <= 0:
                report.still_unfilled += 1
                continue

            symbol = str(order.get("symbol") or hit.get("symbol") or "")
            side = str(order.get("side") or "")
            if not symbol or side not in ("buy", "sell"):
                report.errors.append(f"order_missing_symbol_or_side[{order_no}]")
                continue

            hit_symbol = str(hit.get("symbol") or "").strip()
            if hit_symbol and _normalize(hit_symbol) != _normalize(symbol):
                report.mismatched_symbol += 1
                logger.warning(
                    "fill_reconcile_symbol_mismatch | order=%s date=%s ledger=%s broker=%s "
                    "— 같은 주문번호의 다른 종목이라 기록하지 않는다(계좌 교체 흔적일 수 있다)",
                    order_no, order_date, symbol, hit_symbol,
                )
                continue

            avg_price = (
                _account_avg_price(account_positions, symbol)
                if isinstance(account_positions, dict) else None
            )

            try:
                classification = await tracker.record_fill(
                    order_no=order_no,
                    order_date=order_date,
                    symbol=symbol,
                    exchange=str(order.get("exchange") or ""),
                    side=side,
                    quantity=int(filled_qty),
                    price=fill_price,
                    fill_time=str(hit.get("fill_time") or ""),
                    commda_code="",
                    account_avg_price=avg_price,
                    currency=hit.get("currency"),
                )
            except Exception as exc:
                report.errors.append(f"record_fill_failed[{order_no}]: {exc}")
                continue

            report.recorded_fills += 1
            logger.info(
                "fill_reconciled | order=%s date=%s %s %s x%s @%s class=%s avg_basis=%s",
                order_no, order_date, symbol, side, int(filled_qty), fill_price,
                classification, avg_price,
            )

    if account_positions is None:
        report.skipped_no_account = True
        return report

    try:
        phantoms = tracker.get_phantom_workflow_positions(_account_quantities(account_positions))
    except Exception as exc:
        report.errors.append(f"phantom_query_failed: {exc}")
        return report

    for p in phantoms:
        missing = float(p.get("missing_quantity") or 0)
        if missing <= _QTY_EPSILON:
            continue
        report.phantom_positions += 1
        report.phantom_quantity += missing
        if record_phantom:
            logger.warning(
                "phantom_workflow_position | symbol=%s lot_qty=%s account_qty=%s "
                "missing=%s avg_buy=%s — 자동매매 밖에서 매도된 것으로 추정됩니다",
                p.get("symbol"), p.get("lot_quantity"), p.get("account_quantity"),
                missing, p.get("avg_buy_price"),
            )

    return report
