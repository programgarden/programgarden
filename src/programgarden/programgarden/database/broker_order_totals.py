
import asyncio
import logging
from collections import Counter
from dataclasses import dataclass, field
from datetime import datetime, timezone
import time
from typing import Optional

from .broker_evidence import StartupEvidenceUnavailable, checked_body
from .broker_snapshot import required
from .order_recovery import VerifiedOrderTotal
from .position_reconciliation import ReconciliationUnavailable, quantity

logger = logging.getLogger(__name__)


async def read_stock_order_totals(ls, tracker, orders):
    totals, _ = await _read_stock_order_outcomes(ls, tracker, orders, include_cancellations=False)
    return totals


async def read_stock_order_outcomes(ls, tracker, orders):
    return await _read_stock_order_outcomes(ls, tracker, orders, include_cancellations=True)


def _unfilled_cancellation(tracker, day, original, rows, observed):
    from .order_cancellation import VerifiedUnfilledCancellation

    number = str(required(original, "OrdNo")).lstrip("0")
    ordered = quantity(required(original, "OrdQty"))
    if (ordered <= 0 or any(quantity(required(original, field)) != 0
                           for field in ("ExecQty", "AllExecQty", "UnercQty", "OrgOrdNo"))):
        raise ReconciliationUnavailable("unverified_partial_cancellation")
    children = [row for row in rows if str(required(row, "OrgOrdNo")).lstrip("0") == number]
    if len(children) != 1:
        raise ReconciliationUnavailable("ambiguous_cancellation_chain")
    child = children[0]
    symbol = original.ShtnIsuNo.strip() if original.ShtnIsuNo else str(required(original, "IsuNo")).strip()
    child_symbol = child.ShtnIsuNo.strip() if child.ShtnIsuNo else str(required(child, "IsuNo")).strip()
    if (child_symbol != symbol
            or required(child, "BnsTpCode") != required(original, "BnsTpCode")
            or required(child, "OrdMktCode") != required(original, "OrdMktCode")
            or required(child, "MrcTpNm") != "취소"
            or required(child, "OrdTrxPtnNm") != "취소완료"
            or quantity(required(child, "OrdQty")) != ordered
            or quantity(required(child, "CnfQty")) != ordered
            or any(quantity(required(child, field)) != 0
                   for field in ("ExecQty", "AllExecQty", "UnercQty"))):
        raise ReconciliationUnavailable("unverified_cancellation_chain")
    item = VerifiedUnfilledCancellation(
        tracker.execution_key, tracker.product, tracker.provider, tracker.trading_mode,
        day, number, str(required(child, "OrdNo")), symbol,
        {"1": "sell", "2": "buy"}.get(str(required(original, "BnsTpCode"))),
        ordered, {"81": "NYSE", "82": "NASDAQ"}.get(str(required(original, "OrdMktCode"))), observed)
    item.validate(tracker)
    return item


async def _read_stock_order_outcomes(ls, tracker, orders, *, include_cancellations):
    from programgarden_finance import COSAQ00102

    if tracker.product != "overseas_stock" or not tracker.execution_key:
        raise ReconciliationUnavailable("unsupported_order_recovery_scope")
    dates = sorted({order["order_date"] for order in orders})
    if len(dates) > 20 or len(orders) > 500:
        raise ReconciliationUnavailable("order_recovery_window_too_large")
    totals, cancellations = [], []
    for index, day in enumerate(dates):
        if index:
            await asyncio.sleep(2)
        query = ls.overseas_stock().accno().cosaq00102(COSAQ00102.COSAQ00102InBlock1(
            RecCnt=1, QryTpCode="1", BkseqTpCode="1", OrdMktCode="00", BnsTpCode="0",
            IsuNo="", SrtOrdNo=999999999, OrdDt=day,
            ExecYn="0" if include_cancellations else "1", CrcyCode="000",
            ThdayBnsAppYn="0", LoanBalHldYn="0"))
        observed = datetime.now(timezone.utc)
        response = await query.req_async()
        await checked_body(response, "COSAQ00102", query)
        expected = {str(row["order_no"]).lstrip("0") for row in orders if row["order_date"] == day}
        found = set()
        for row in response.block3:
            number = str(required(row, "OrdNo")).lstrip("0")
            if number not in expected:
                continue
            if number in found:
                raise ReconciliationUnavailable("ambiguous_broker_order_total")
            found.add(number)
            item = _order_outcome(tracker, response.block1.OrdDt, row, response.block3, observed,
                                  include_cancellations=include_cancellations)
            (totals if isinstance(item, VerifiedOrderTotal) else cancellations).append(item)
        if found != expected:
            raise ReconciliationUnavailable("broker_order_total_unavailable")
    return totals, cancellations


def _order_outcome(tracker, day, row, rows, observed, *, include_cancellations):
    number = str(required(row, "OrdNo")).lstrip("0")
    symbol = row.ShtnIsuNo.strip() if row.ShtnIsuNo else str(required(row, "IsuNo")).strip()
    side = {"1": "sell", "2": "buy"}.get(str(required(row, "BnsTpCode")))
    filled = quantity(required(row, "ExecQty"))
    if quantity(required(row, "AllExecQty")) != filled:
        raise ReconciliationUnavailable("order_chain_requires_reconciliation")
    original = required(row, "OrgOrdNo")
    if original != 0:
        raise ReconciliationUnavailable("order_chain_requires_reconciliation")
    if include_cancellations and filled == 0:
        return _unfilled_cancellation(tracker, day, row, rows, observed)
    total = VerifiedOrderTotal(
        tracker.execution_key, tracker.product, tracker.provider, tracker.trading_mode,
        day, number, symbol, side,
        quantity(required(row, "OrdQty")), filled,
        quantity(required(row, "OvrsExecPrc")), quantity(required(row, "UnercQty")),
        str(required(row, "CrcyCode")), str(required(row, "ExecTime")), observed,
        original_order_no=str(original),
    )
    total.validate(tracker)
    return total


DRAIN_MAX_CALLS = 20
STARTUP_DRAIN_BUDGET_SEC = 40.0
PERIODIC_DRAIN_BUDGET_SEC = 40.0
DRAIN_DEADLINE_SEC = 50.0
DRAIN_MAX_CONSECUTIVE_FAILURES = 2
_PRICE_EPSILON = 1e-6


@dataclass
class OrderDrainReport:
    recovered: list = field(default_factory=list)
    cancelled: list = field(default_factory=list)
    live: list = field(default_factory=list)
    unverified: list = field(default_factory=list)
    not_read: list = field(default_factory=list)
    dates_read: list = field(default_factory=list)
    failed_reads: list = field(default_factory=list)
    calls: int = 0
    stopped: Optional[str] = None

    def live_keys(self):
        return {(order["order_date"], str(order["order_no"]).lstrip("0")) for order in self.live}

    def summary(self):
        reasons = Counter(reason.split(":")[0] for _, reason in self.unverified)
        return {
            "recovered_orders": len(self.recovered),
            "cancelled_orders": len(self.cancelled),
            "live_orders": len(self.live),
            "unverified_orders": len(self.unverified),
            "unverified_reasons": dict(sorted(reasons.items())),
            "not_read_orders": len(self.not_read),
            "dates_read": len(self.dates_read),
            "failed_reads": len(self.failed_reads),
            "ls_calls": self.calls,
            "stopped": self.stopped,
        }


def current_business_dates(now=None):
    from zoneinfo import ZoneInfo

    moment = now or datetime.now(timezone.utc)
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=timezone.utc)
    return {moment.astimezone(zone).strftime("%Y%m%d")
            for zone in (ZoneInfo("Asia/Seoul"), ZoneInfo("America/New_York"), timezone.utc)}


def order_book_dates(created_at, order_date):
    from zoneinfo import ZoneInfo

    try:
        moment = datetime.fromisoformat(str(created_at))
    except (TypeError, ValueError):
        return None
    moment = moment.astimezone()
    dates = {zone: moment.astimezone(zone).strftime("%Y%m%d")
             for zone in (ZoneInfo("Asia/Seoul"), ZoneInfo("America/New_York"), timezone.utc)}
    if str(order_date) not in set(dates.values()) | {moment.strftime("%Y%m%d")}:
        return None
    return sorted({dates[ZoneInfo("Asia/Seoul")], dates[ZoneInfo("America/New_York")]}, reverse=True)


def recovery_memo(context):
    memo = getattr(context, "_order_recovery_done_dates", None)
    if not isinstance(memo, set):
        memo = set()
        setattr(context, "_order_recovery_done_dates", memo)
    return memo


async def read_order_book(ls, day, *, max_pages=DRAIN_MAX_CALLS):
    from programgarden_finance import COSAQ00102
    from programgarden_finance.ls.tr_helpers import occurs_complete

    query = ls.overseas_stock().accno().cosaq00102(COSAQ00102.COSAQ00102InBlock1(
        RecCnt=1, QryTpCode="1", BkseqTpCode="1", OrdMktCode="00", BnsTpCode="0",
        IsuNo="", SrtOrdNo=999999999, OrdDt=day, ExecYn="0", CrcyCode="000",
        ThdayBnsAppYn="0", LoanBalHldYn="0"))
    observed = datetime.now(timezone.utc)
    walk = getattr(query, "occurs_req_async", None)
    if callable(walk):
        pages = await walk(delay=2, max_pages=max(1, int(max_pages)))
        if not occurs_complete(pages):
            raise StartupEvidenceUnavailable("COSAQ00102: incomplete_continuation")
    else:
        pages = [await query.req_async()]
    rows = []
    for index, page in enumerate(pages):
        await checked_body(page, "COSAQ00102", query, more_pages=index < len(pages) - 1)
        rows.extend(page.block3)
    return rows, observed, len(pages)


def _with_order_facts(tracker, orders):
    import sqlite3

    scope = tracker.product, tracker.provider, tracker.trading_mode
    with sqlite3.connect(tracker.db_path) as conn:
        columns = {row[1] for row in conn.execute("PRAGMA table_info(workflow_orders)")}
        extra = [name for name in ("price_type", "placed_at", "broker_order_date") if name in columns]
        for order in orders:
            row = conn.execute(f"""SELECT price, created_at{''.join(', ' + name for name in extra)}
                FROM workflow_orders WHERE product=? AND provider=? AND trading_mode=?
                AND order_date=? AND ltrim(order_no,'0')=?""",
                (*scope, order["order_date"], str(order["order_no"]).lstrip("0"))).fetchone()
            values = dict(zip(["price", "created_at", *extra], row)) if row else {}
            for name in ("price", "created_at", "price_type", "placed_at", "broker_order_date"):
                order[name] = values.get(name)
    return orders


LIMIT_PRICE_TYPES = frozenset({"00", "M1", "M2"})


def _placement_books(order):
    if order.get("placed_at"):
        return order_book_dates(order["placed_at"], order["order_date"])
    return order_book_dates(order.get("created_at"), order["order_date"])


def _candidate_books(order):
    stored = str(order.get("broker_order_date") or "").strip()
    if stored:
        return [stored] if len(stored) == 8 and stored.isdigit() else None
    return _placement_books(order)


def _is_own_row(row, order):
    from .position_reconciliation import normalized_symbol

    if str(required(row, "OrgOrdNo")).strip().lstrip("0"):
        return False
    symbol = row.ShtnIsuNo.strip() if row.ShtnIsuNo else str(required(row, "IsuNo")).strip()
    side = {"1": "sell", "2": "buy"}.get(str(required(row, "BnsTpCode")))
    return (normalized_symbol(symbol, "overseas_stock") == normalized_symbol(order["symbol"], "overseas_stock")
            and side == order["side"]
            and quantity(required(row, "OrdQty")) == quantity(order["quantity"]))


def _drain_outcome(tracker, order, books, live_dates):
    number = str(order["order_no"]).lstrip("0")
    numbered = {day: [row for row in rows if str(required(row, "OrdNo")).lstrip("0") == number]
                for day, (rows, _) in books.items()}
    if not any(numbered.values()):
        raise ReconciliationUnavailable("broker_order_total_unavailable")
    own = [(day, row) for day, rows in numbered.items() for row in rows if _is_own_row(row, order)]
    if not own:
        raise ReconciliationUnavailable("not_own_order")
    if len(own) > 1:
        raise ReconciliationUnavailable(
            "ambiguous_order_book" if len({day for day, _ in own}) > 1 else "ambiguous_broker_order_total")
    day, row = own[0]
    rows, observed = books[day]
    resting = quantity(required(row, "UnercQty"))
    children = [other for other in rows if str(required(other, "OrgOrdNo")).lstrip("0") == number]
    if resting > 0 and not children:
        if day in live_dates:
            return "live", None
        raise ReconciliationUnavailable("open_on_past_business_date")
    item = _order_outcome(tracker, order["order_date"], row, rows, observed, include_cancellations=True)
    limit = order.get("price")
    price_type = order.get("price_type")
    has_limit = price_type in LIMIT_PRICE_TYPES if price_type else True
    if isinstance(item, VerifiedOrderTotal) and has_limit and limit and float(limit) > 0:
        price = float(item.average_price)
        if ((order["side"] == "sell" and price < float(limit) - _PRICE_EPSILON)
                or (order["side"] == "buy" and price > float(limit) + _PRICE_EPSILON)):
            raise ReconciliationUnavailable("fill_price_outside_limit")
    return "verified", item


async def drain_stock_order_outcomes(ls, tracker, *, budget_seconds, done_dates,
                                     now=None, clock=time.monotonic,
                                     max_calls=None, deadline_seconds=None):
    from .order_recovery import orders_needing_recovery
    from .order_cancellation import VerifiedUnfilledCancellation

    if tracker.product != "overseas_stock" or not tracker.execution_key:
        raise ReconciliationUnavailable("unsupported_order_recovery_scope")
    max_calls = DRAIN_MAX_CALLS if max_calls is None else max_calls
    deadline_seconds = DRAIN_DEADLINE_SEC if deadline_seconds is None else deadline_seconds
    report = OrderDrainReport()
    live_dates = current_business_dates(now)
    groups = {}
    for order in _with_order_facts(tracker, orders_needing_recovery(tracker)):
        candidates = _candidate_books(order)
        if not candidates:
            report.unverified.append((order, "order_time_unknown"))
            continue
        order["books"] = candidates
        groups.setdefault(candidates[0], []).append(order)
    keys = sorted((key for key in groups if key not in done_dates), reverse=True)
    started = clock()
    cache, failed = {}, {}
    state = {"consecutive_failures": 0}
    revision = tracker.fill_revision

    def stop(reason, index):
        report.stopped = report.stopped or reason
        report.not_read.extend(order for key in keys[index:] for order in groups[key])

    async def ensure(day):
        if day in cache:
            return "ok"
        if day in failed:
            return "failed"
        left_calls = max_calls - report.calls
        left_time = deadline_seconds - (clock() - started)
        if left_calls <= 0 or left_time <= min(1.0, deadline_seconds / 10):
            return "budget"
        if report.calls:
            await asyncio.sleep(2)
        try:
            rows, observed, pages = await asyncio.wait_for(
                read_order_book(ls, day, max_pages=left_calls), timeout=left_time)
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            report.calls += 1
            failed[day] = f"{type(exc).__name__}:{exc}"
            report.failed_reads.append((day, failed[day]))
            state["consecutive_failures"] += 1
            if state["consecutive_failures"] >= DRAIN_MAX_CONSECUTIVE_FAILURES:
                report.stopped = f"read_failed:{day}:{failed[day]}"
            return "failed"
        report.calls += pages
        state["consecutive_failures"] = 0
        cache[day] = (rows, observed)
        report.dates_read.append(day)
        return "ok"

    for index, key in enumerate(keys):
        if index and clock() - started >= budget_seconds:
            return stop("budget", index) or report
        needed = sorted({day for order in groups[key] for day in order["books"]}, reverse=True)
        for day in needed:
            result = await ensure(day)
            if result == "budget":
                return stop("budget", index) or report
            if report.stopped:
                break
        group_live = group_unread = False
        for position, order in enumerate(groups[key]):
            if any(day not in cache for day in order["books"]):
                report.not_read.append(order)
                group_unread = True
                continue
            try:
                outcome, item = _drain_outcome(
                    tracker, order, {day: cache[day] for day in order["books"]}, live_dates)
            except ReconciliationUnavailable as exc:
                report.unverified.append((order, str(exc)))
                continue
            if outcome == "live":
                group_live = True
                report.live.append(order)
                continue
            try:
                if isinstance(item, VerifiedUnfilledCancellation):
                    await tracker.recover_order_totals(
                        [], cancellations=[item], expected_revision=revision)
                    report.cancelled.append((order["order_date"], item.order_no))
                else:
                    report.recovered.extend(await tracker.recover_order_totals(
                        [item], expected_revision=revision))
            except ReconciliationUnavailable as exc:
                if str(exc).startswith("ledger_changed"):
                    report.stopped = str(exc)
                    report.not_read.extend(groups[key][position:])
                    report.not_read.extend(order for later in keys[index + 1:] for order in groups[later])
                    return report
                report.unverified.append((order, str(exc)))
                continue
            revision = tracker.fill_revision
        if not group_unread and not group_live and key not in live_dates:
            done_dates.add(key)
        if report.stopped:
            report.not_read.extend(order for later in keys[index + 1:] for order in groups[later])
            return report
    return report
