from __future__ import annotations

from enum import Enum
from typing import Dict, Optional

from pydantic import BaseModel, ConfigDict, Field


class RetryAdvice(str, Enum):

    DO_NOT_RETRY = "do_not_retry"

    RETRY_AFTER_FIX = "retry_after_fix"

    RETRY_LATER = "retry_later"

    UNKNOWN = "unknown"


class OrderRejectInfo(BaseModel):

    rsp_cd: str = Field(
        description="LS Securities response code, e.g. '40570'. '00000' means success.",
    )
    cause: str = Field(
        description=(
            "One-sentence English explanation of why the order was rejected. "
            "Falls back to raw_msg when the code is not in the mapping table."
        ),
    )
    tip: Optional[str] = Field(
        default=None,
        description=(
            "Single-line English remediation hint. None when the code is "
            "unmapped (no known fix to suggest)."
        ),
    )
    raw_msg: str = Field(
        default="",
        description="Original LS broker message (rsp_msg / error_msg), always included.",
    )
    retry: RetryAdvice = Field(
        default=RetryAdvice.UNKNOWN,
        description=(
            "Whether re-sending the same order could succeed. UNKNOWN means the "
            "code is unobserved — read raw_msg and decide, do not blind-retry."
        ),
    )
    known: bool = Field(
        description=(
            "True when a structured cause/tip is available (from the "
            "reject-code table OR a recognized order-lifecycle case); False "
            "when only the raw broker message is available."
        ),
    )

    model_config = ConfigDict(extra="forbid")


class EmptyOrderReason(str, Enum):

    NO_SIGNAL = "no_signal"

    FETCH_FAILED = "fetch_failed"

    NO_SYMBOL = "no_symbol"

    MARKET_CLOSED = "market_closed"

    CLOSE_SIDE_MISMATCH = "close_side_mismatch"

    CLOSE_ALREADY_SENT = "close_already_sent"

    FRACTIONAL_ONLY = "fractional_only"


LS_OVERSEAS_DESK_PHONE = "02-3779-8888"


OVERSEAS_STOCK_REJECT_CODES: Dict[str, Dict[str, str]] = {
    "IGW40011": {
        "retry": RetryAdvice.RETRY_AFTER_FIX.value,
        "cause": "The order quantity failed the LS gateway's data-type validation (non-integer quantity).",
        "tip": "Order quantities must be integers; floor fractional quantities before ordering.",
    },
    "02201": {
        "retry": RetryAdvice.RETRY_AFTER_FIX.value,
        "cause": "The account does not have enough cash to place this order.",
        "tip": "Reduce the quantity or price, or deposit more cash, then retry.",
    },
    "02259": {
        "retry": RetryAdvice.DO_NOT_RETRY.value,
        "cause": "No order exists for the original order number given.",
        "tip": (
            "Re-read the open orders and use an order number from that list; "
            "the number may be wrong or the order may already be gone."
        ),
    },
    "03053": {
        "retry": RetryAdvice.DO_NOT_RETRY.value,
        "cause": (
            "The broker does not recognize the symbol on the market the order was sent to. "
            "For a symbol the account already holds, this means it is not listed on either "
            "market the order API accepts (NYSE/AMEX or NASDAQ) — an OTC issue, for example."
        ),
        "tip": (
            "If the account does not hold this symbol, check the ticker spelling and its exchange. "
            "If the account does hold it, the symbol is most likely OTC and the API cannot trade it "
            f"at all — call the LS Securities overseas desk at {LS_OVERSEAS_DESK_PHONE} and ask them "
            "to sell it; LS finds a local broker during US regular hours."
        ),
    },
    "02611": {
        "retry": RetryAdvice.RETRY_LATER.value,
        "cause": (
            "The broker's trading session for this market is not open (before the open or "
            "after the close), so the order was not placed."
        ),
        "tip": (
            "Nothing to fix in the order: it goes through on a run while the session is open. "
            "To stop these attempts, limit the automation's trading hours to the session."
        ),
    },
    "03759": {
        "retry": RetryAdvice.DO_NOT_RETRY.value,
        "cause": (
            "The original order has no remaining quantity to modify or cancel "
            "(it was already filled or already cancelled)."
        ),
        "tip": (
            "Re-read the order status before retrying — a filled order cannot be "
            "cancelled, and an already-cancelled order needs no action."
        ),
    },
}
OVERSEAS_FUTURES_REJECT_CODES: Dict[str, Dict[str, str]] = {
    "01410": {
        "retry": RetryAdvice.RETRY_LATER.value,
        "cause": (
            "LS paper (mock) trading is closed for this session (weekend, holiday or "
            "outside its business day), so the order was not placed."
        ),
        "tip": (
            "The same order goes through once LS paper trading opens for the session, "
            "which can be later than the exchange's own open. Gating orders to the "
            "futures session hours (e.g. a SessionGateNode) reduces these rejections "
            "but does not remove them."
        ),
    },
}

KOREA_STOCK_REJECT_CODES: Dict[str, Dict[str, str]] = {
    "01524": {
        "retry": RetryAdvice.DO_NOT_RETRY.value,
        "cause": "The broker does not recognize the symbol code.",
        "tip": "Check the symbol code — Korean issues are 6 digits, optionally prefixed with 'A'.",
    },
    "03056": {
        "retry": RetryAdvice.DO_NOT_RETRY.value,
        "cause": "No order exists for the original order number given.",
        "tip": (
            "Re-read the open orders (t0425) and use an order number from that "
            "list; the number may be wrong or the order may already be gone."
        ),
    },
    "03181": {
        "retry": RetryAdvice.RETRY_AFTER_FIX.value,
        "cause": "The order price is below the daily lower price limit.",
        "tip": (
            "Korean equities trade inside a daily price band. Move the price "
            "inside the band (the quote TR reports the upper/lower limits)."
        ),
    },
}

MARKET_CLOSED_REJECT_CODES: Dict[str, frozenset] = {
    "overseas_stock": frozenset({"02611"}),
}


def is_market_closed_reject(market: str, rsp_cd: object) -> bool:
    code = str(rsp_cd or "").strip()
    return bool(code) and code in MARKET_CLOSED_REJECT_CODES.get(market, frozenset())


OVERSEAS_STOCK_ORDER_MARKET_CODES: Dict[str, str] = {
    "NYSE": "81", "AMEX": "81", "NASDAQ": "82", "81": "81", "82": "82",
}

UNSUPPORTED_MARKET_RSP_CD = "PG_UNSUPPORTED_MARKET"


def looks_like_otc_ticker(symbol: object) -> bool:
    s = str(symbol or "").strip().upper()
    return len(s) == 5 and s.endswith("F") and s.isalpha()


def unsupported_market_reject(exchange: object, symbol: str = "") -> OrderRejectInfo:
    shown = str(exchange) if exchange not in (None, "") else "unknown"
    otc_hint = (
        " The ticker is 5 letters ending in F, which usually means the issue moved to OTC."
        if looks_like_otc_ticker(symbol) else ""
    )
    return OrderRejectInfo(
        rsp_cd=UNSUPPORTED_MARKET_RSP_CD,
        cause=(
            f"This symbol's market ({shown}) is not one the order API can address — "
            f"it accepts NYSE/AMEX and NASDAQ only. OTC issues arrive this way.{otc_hint}"
        ),
        tip=(
            "ProgramGarden cannot place this order. Call the LS Securities overseas desk at "
            f"{LS_OVERSEAS_DESK_PHONE} and ask them to sell it — LS finds a local broker to "
            "take the shares during US regular hours. Automation cannot reach this symbol."
        ),
        raw_msg="",
        retry=RetryAdvice.DO_NOT_RETRY,
        known=True,
    )


_MARKET_TABLES: Dict[str, Dict[str, Dict[str, str]]] = {
    "overseas_stock": OVERSEAS_STOCK_REJECT_CODES,
    "overseas_futures": OVERSEAS_FUTURES_REJECT_CODES,
    "korea_stock": KOREA_STOCK_REJECT_CODES,
}


ORDER_ACCEPTED_RSP_CDS = frozenset({"00000", "00039", "00040", "00156"})


def diagnose_missing_order_no(
    market: str, rsp_cd: str, raw_msg: str = ""
) -> OrderRejectInfo:
    rsp_cd = str(rsp_cd or "")
    raw_msg = str(raw_msg or "")

    if rsp_cd and rsp_cd not in ORDER_ACCEPTED_RSP_CDS:
        return map_reject_code(market, rsp_cd, raw_msg)

    return OrderRejectInfo(
        rsp_cd=rsp_cd,
        cause=(
            "Order accepted but no order number returned "
            "(likely market closed or broker delay)"
        ),
        tip=(
            "Verify market hours and re-query open orders to confirm whether "
            "the order was actually placed."
        ),
        retry=RetryAdvice.DO_NOT_RETRY,
        raw_msg=raw_msg,
        known=True,
    )


def map_reject_code(market: str, rsp_cd: str, raw_msg: str = "") -> OrderRejectInfo:
    rsp_cd = str(rsp_cd or "")
    raw_msg = str(raw_msg or "")

    table = _MARKET_TABLES.get(market, {})
    entry = table.get(rsp_cd)

    if entry is not None:
        cause = entry.get("cause") or raw_msg or (
            f"Order rejected by broker (code {rsp_cd}, no diagnostic mapping)"
        )
        tip = entry.get("tip") or None
        advice = entry.get("retry") or RetryAdvice.UNKNOWN.value
        return OrderRejectInfo(
            rsp_cd=rsp_cd,
            cause=cause,
            tip=tip,
            raw_msg=raw_msg,
            retry=RetryAdvice(advice),
            known=True,
        )

    cause = raw_msg or f"Order rejected by broker (code {rsp_cd}, no diagnostic mapping)"
    return OrderRejectInfo(
        rsp_cd=rsp_cd,
        cause=cause,
        tip=None,
        retry=RetryAdvice.UNKNOWN,
        raw_msg=raw_msg,
        known=False,
    )
