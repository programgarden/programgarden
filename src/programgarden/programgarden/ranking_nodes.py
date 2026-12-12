
from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation
from typing import Any, Awaitable, Callable, Dict, List, Optional, Tuple

MAX_RANKING_REQUESTS = 5
RANKING_LIMIT_MIN = 1
RANKING_LIMIT_MAX = 100
DEFAULT_RANKING_LIMIT = 20

SUCCESS_CODES = frozenset({"00000", "00136"})

KOREA_RANKING_TRS: Dict[str, str] = {
    "change_rate_up": "t1441",
    "change_rate_down": "t1441",
    "volume": "t1452",
    "trading_value": "t1463",
    "market_cap": "t1444",
}
KOREA_MARKET_CODES: Dict[str, str] = {"all": "0", "KOSPI": "1", "KOSDAQ": "2"}
KOREA_MARKET_CAP_UPCODES: Dict[str, str] = {"KOSPI": "001", "KOSDAQ": "301"}

KOREA_TRADING_VALUE_UNITS: Dict[str, Optional[str]] = {
    "t1441": "as_returned", "t1452": None, "t1463": "KRW_million", "t1444": None,
}
KOREA_MARKET_CAP_UNITS: Dict[str, Optional[str]] = {
    "t1441": "as_returned", "t1452": None, "t1463": "KRW_million", "t1444": "KRW_100million",
}

OVERSEAS_RANK_CODES: Dict[str, str] = {
    "change_rate_up": "0",
    "change_rate_down": "1",
    "volume": "2",
    "trading_value": "3",
    "turnover": "4",
    "market_cap": "5",
    "high_52w": "6",
    "low_52w": "7",
}
OVERSEAS_MARKET_CODES: Dict[str, str] = {"all": "1", "NYSE": "2", "NASDAQ": "3", "ETF": "4"}
KEYSYMBOL_EXCHANGES: Dict[str, str] = {"81": "NYSE", "82": "NASDAQ"}

_UP_SIGNS = frozenset({"1", "2", "+"})
_DOWN_SIGNS = frozenset({"4", "5", "-"})
_FLAT_SIGNS = frozenset({"3"})


class RankingNodeError(RuntimeError):
    """"""


@dataclass(frozen=True)
class RankingRequest:
    ranking_type: str
    market: str
    limit: int
    tr_code: str


@dataclass
class RankingPage:

    rows: List[Any]
    more: bool
    cursor: Any = None
    cont_key: str = ""


@dataclass
class RankingResult:
    rows: List[Any] = field(default_factory=list)
    requests: int = 0


def _limit(config: Dict[str, Any], tr_code: str) -> int:
    raw = config.get("limit", DEFAULT_RANKING_LIMIT)
    if raw is None:
        raw = DEFAULT_RANKING_LIMIT
    if isinstance(raw, bool) or not isinstance(raw, int):
        raise RankingNodeError(f"{tr_code}: limit must be a whole number from 1 to 100 (got {raw!r})")
    if not RANKING_LIMIT_MIN <= raw <= RANKING_LIMIT_MAX:
        raise RankingNodeError(f"{tr_code}: limit must be from 1 to 100 (got {raw})")
    return raw


def korea_ranking_request(config: Dict[str, Any]) -> RankingRequest:
    ranking_type = config.get("ranking_type") or "change_rate_up"
    tr_code = KOREA_RANKING_TRS.get(ranking_type)
    if tr_code is None:
        raise RankingNodeError(
            f"t1441: unsupported ranking_type {ranking_type!r}; choose one of {', '.join(KOREA_RANKING_TRS)}"
        )
    market = config.get("market") or "all"
    if market not in KOREA_MARKET_CODES:
        raise RankingNodeError(f"{tr_code}: unsupported market {market!r}; choose all, KOSPI or KOSDAQ")
    if tr_code == "t1444" and market not in KOREA_MARKET_CAP_UPCODES:
        raise RankingNodeError(
            "t1444: market_cap ranks one market at a time; choose market KOSPI or KOSDAQ (not all)"
        )
    return RankingRequest(ranking_type, market, _limit(config, tr_code), tr_code)


def overseas_ranking_request(config: Dict[str, Any]) -> RankingRequest:
    ranking_type = config.get("ranking_type") or "change_rate_up"
    if ranking_type not in OVERSEAS_RANK_CODES:
        raise RankingNodeError(
            f"g3112: unsupported ranking_type {ranking_type!r}; choose one of {', '.join(OVERSEAS_RANK_CODES)}"
        )
    market = config.get("market") or "all"
    if market not in OVERSEAS_MARKET_CODES:
        raise RankingNodeError(f"g3112: unsupported market {market!r}; choose all, NYSE, NASDAQ or ETF")
    return RankingRequest(ranking_type, market, _limit(config, "g3112"), "g3112")


def korea_in_block(request: RankingRequest, idx: int = 0):
    tr = request.tr_code
    if tr == "t1441":
        from programgarden_finance.ls.korea_stock.ranking.t1441.blocks import T1441InBlock
        return T1441InBlock(
            gubun1=KOREA_MARKET_CODES[request.market],
            gubun2="0" if request.ranking_type == "change_rate_up" else "1",
            gubun3="0",
            idx=idx,
        )
    if tr == "t1452":
        from programgarden_finance.ls.korea_stock.ranking.t1452.blocks import T1452InBlock
        return T1452InBlock(gubun=KOREA_MARKET_CODES[request.market], jnilgubun="1", idx=idx)
    if tr == "t1463":
        from programgarden_finance.ls.korea_stock.ranking.t1463.blocks import T1463InBlock
        return T1463InBlock(gubun=KOREA_MARKET_CODES[request.market], jnilgubun="0", idx=idx)
    if tr == "t1444":
        from programgarden_finance.ls.korea_stock.ranking.t1444.blocks import T1444InBlock
        return T1444InBlock(upcode=KOREA_MARKET_CAP_UPCODES[request.market], idx=idx)
    raise RankingNodeError(f"{tr}: no request builder")


def overseas_in_block(request: RankingRequest, cts_value: str = ""):
    from programgarden_finance.ls.overseas_stock.market.g3112.blocks import G3112InBlock
    return G3112InBlock(
        delaygb="R",
        natcode="US",
        exgubun=OVERSEAS_MARKET_CODES[request.market],
        rankgubun=OVERSEAS_RANK_CODES[request.ranking_type],
        cts_value=cts_value or "",
    )


def check_response(tr_code: str, response: Any) -> None:
    if response is None:
        raise RankingNodeError(f"{tr_code}: no response")
    error_msg = (getattr(response, "error_msg", None) or "").strip()
    if error_msg:
        raise RankingNodeError(f"{tr_code}: {error_msg}")
    status = getattr(response, "status_code", None)
    if status is not None and status >= 400:
        raise RankingNodeError(f"{tr_code}: HTTP {status}")
    code = (getattr(response, "rsp_cd", "") or "").strip()
    if code not in SUCCESS_CODES:
        message = (getattr(response, "rsp_msg", "") or "").strip()
        raise RankingNodeError(f"{tr_code}: {code or '(no code)'} {message or '(no message)'}".rstrip())


def _header_more(response: Any) -> Tuple[bool, str]:
    header = getattr(response, "header", None)
    more = (getattr(header, "tr_cont", "") or "").strip().upper() == "Y"
    return more, (getattr(header, "tr_cont_key", "") or "")


def korea_page(tr_code: str, response: Any) -> RankingPage:
    check_response(tr_code, response)
    more, cont_key = _header_more(response)
    cont = getattr(response, "cont_block", None)
    idx = getattr(cont, "idx", None) if cont is not None else None
    return RankingPage(rows=list(getattr(response, "block", None) or []), more=more and bool(idx),
                       cursor=idx, cont_key=cont_key)


def overseas_page(response: Any) -> RankingPage:
    check_response("g3112", response)
    more, cont_key = _header_more(response)
    block = getattr(response, "block", None)
    cts = (getattr(block, "cts_value", "") or "").strip() if block is not None else ""
    return RankingPage(rows=list(getattr(response, "block1", None) or []), more=more and bool(cts),
                       cursor=cts, cont_key=cont_key)


async def collect_pages(
    fetch_page: Callable[[Any, str], Awaitable[RankingPage]],
    *,
    limit: int,
    row_key: Callable[[Any], str],
    max_requests: int = MAX_RANKING_REQUESTS,
) -> RankingResult:
    result = RankingResult()
    seen = set()
    cursor: Any = None
    cont_key = ""
    while result.requests < max_requests:
        page = await fetch_page(cursor, cont_key)
        result.requests += 1
        for row in page.rows:
            key = row_key(row)
            if not key or key in seen:
                continue
            seen.add(key)
            result.rows.append(row)
        if len(result.rows) >= limit or not page.more:
            break
        cursor, cont_key = page.cursor, page.cont_key
    result.rows = result.rows[:limit]
    return result


def _signed(value: Any, sign: str) -> Any:
    if value is None:
        return None
    if sign in _FLAT_SIGNS:
        return 0 if isinstance(value, int) else 0.0
    if sign in _UP_SIGNS:
        return abs(value)
    if sign in _DOWN_SIGNS:
        return -abs(value)
    return value


def _number(raw: Any, *, integral: bool = False) -> Any:
    if raw is None or isinstance(raw, bool):
        return None
    if isinstance(raw, (int, float)):
        value = Decimal(str(raw))
    else:
        text = str(raw).strip().replace(",", "")
        if not text:
            return None
        try:
            value = Decimal(text)
        except InvalidOperation:
            return None
    if not value.is_finite():
        return None
    if integral and value == value.to_integral_value():
        return int(value)
    return float(value)


def keysymbol_exchange(keysymbol: str, symbol: str) -> Tuple[Optional[str], str]:
    key = (keysymbol or "").strip()
    sym = (symbol or "").strip()
    prefix = key[:2]
    if sym and prefix in KEYSYMBOL_EXCHANGES and key[2:] == sym:
        return KEYSYMBOL_EXCHANGES[prefix], "keysymbol"
    return None, "unavailable"


class RankingRowBuilder:

    @staticmethod
    def korea_row(rank: int, item: Any, tr_code: str, market: Optional[str]) -> Dict[str, Any]:
        sign = str(getattr(item, "sign", "") or "").strip()
        trading_value = getattr(item, "value", None) if KOREA_TRADING_VALUE_UNITS[tr_code] else None
        market_cap = getattr(item, "total", None) if KOREA_MARKET_CAP_UNITS[tr_code] else None
        session = tr_code == "t1441"
        return {
            "rank": rank,
            "symbol": str(getattr(item, "shcode", "") or "").strip(),
            "exchange": "KRX",
            "market": market,
            "name": str(getattr(item, "hname", "") or "").strip(),
            "price": getattr(item, "price", None),
            "open": getattr(item, "open", None) if session else None,
            "high": getattr(item, "high", None) if session else None,
            "low": getattr(item, "low", None) if session else None,
            "sign": sign,
            "change": _signed(getattr(item, "change", None), sign),
            "change_pct": _signed(getattr(item, "diff", None), sign),
            "volume": getattr(item, "volume", None),
            "trading_value": trading_value,
            "trading_value_unit": KOREA_TRADING_VALUE_UNITS[tr_code] if trading_value is not None else None,
            "market_cap": market_cap,
            "market_cap_unit": KOREA_MARKET_CAP_UNITS[tr_code] if market_cap is not None else None,
            "product": "korea_stock",
            "source_tr": tr_code,
        }

    @staticmethod
    def korea_symbol(row: Dict[str, Any]) -> Dict[str, Any]:
        return {
            "exchange": row["exchange"],
            "market": row["market"],
            "symbol": row["symbol"],
            "name": row["name"],
            "product": "korea_stock",
        }

    @staticmethod
    def overseas_row(rank: int, item: Any) -> Dict[str, Any]:
        symbol = str(getattr(item, "symbol", "") or "").strip()
        keysymbol = str(getattr(item, "keysymbol", "") or "").strip()
        exchange, exchange_source = keysymbol_exchange(keysymbol, symbol)
        sign = str(getattr(item, "sign", "") or "").strip()
        trading_value = _number(getattr(item, "amount", None), integral=True)
        market_cap = _number(getattr(item, "shareprc", None), integral=True)
        return {
            "rank": rank,
            "symbol": symbol,
            "exchange": exchange,
            "exchange_source": exchange_source,
            "name": str(getattr(item, "korname", "") or "").strip(),
            "exchange_name": str(getattr(item, "exsymbol", "") or "").strip(),
            "keysymbol": keysymbol,
            "price": _number(getattr(item, "price", None)),
            "sign": sign,
            "change": _signed(_number(getattr(item, "diff", None)), sign),
            "change_pct": _signed(_number(getattr(item, "rate", None)), sign),
            "volume": _number(getattr(item, "volume", None), integral=True),
            "trading_value": trading_value,
            "trading_value_unit": "as_returned" if trading_value is not None else None,
            "turnover": _number(getattr(item, "trgt", None)),
            "market_cap": market_cap,
            "market_cap_unit": "as_returned" if market_cap is not None else None,
            "high_52w": _number(getattr(item, "high52p", None)),
            "low_52w": _number(getattr(item, "low52p", None)),
            "product": "overseas_stock",
            "source_tr": "g3112",
        }

    @staticmethod
    def overseas_symbol(row: Dict[str, Any]) -> Dict[str, Any]:
        return {
            "exchange": row["exchange"],
            "symbol": row["symbol"],
            "name": row["name"],
            "product": "overseas_stock",
        }


def korea_outputs(request: RankingRequest, items: List[Any]) -> Dict[str, Any]:
    market = None if request.market == "all" else request.market
    rankings = [
        RankingRowBuilder.korea_row(rank, item, request.tr_code, market)
        for rank, item in enumerate(items, 1)
    ]
    symbols = [RankingRowBuilder.korea_symbol(row) for row in rankings if row["symbol"]]
    if market is None:
        for symbol in symbols:
            del symbol["market"]
    return {"rankings": rankings, "symbols": symbols, "count": len(rankings)}


def overseas_outputs(items: List[Any]) -> Dict[str, Any]:
    rankings = [RankingRowBuilder.overseas_row(rank, item) for rank, item in enumerate(items, 1)]
    symbols = [RankingRowBuilder.overseas_symbol(row) for row in rankings if row["exchange"] and row["symbol"]]
    return {"rankings": rankings, "symbols": symbols, "count": len(rankings)}


