
from enum import Enum
from typing import Optional, Dict, Any, List, Literal, ClassVar, Set
from pydantic import BaseModel, ConfigDict, Field

from programgarden_core.models.field_binding import FieldSchema, FieldType, FieldCategory
from programgarden_core.models.resilience import (
    ResilienceConfig,
    RetryableError,
    FallbackMode,
)
from programgarden_core.models.connection_rule import ConnectionRule, RateLimitConfig


class ProductScope(str, Enum):
    STOCK = "overseas_stock"
    FUTURES = "overseas_futures"
    KOREA_STOCK = "korea_stock"
    ALL = "all"


class BrokerProvider(str, Enum):
    LS = "ls-sec.co.kr"
    ALL = "all"


class NodeCategory(str, Enum):
    """
    노드 카테고리 (11개 - 금융 도메인 기준)

    투자자가 직관적으로 이해할 수 있는 금융 용어 기반 분류
    """

    INFRA = "infra"

    ACCOUNT = "account"

    MARKET = "market"

    CONDITION = "condition"

    ORDER = "order"

    RISK = "risk"

    SCHEDULE = "schedule"

    DATA = "data"

    ANALYSIS = "analysis"

    DISPLAY = "display"

    SYSTEM = "system"

    MESSAGING = "messaging"

    AI = "ai"


class Position(BaseModel):
    """클라이언트 UI용 노드 위치"""

    x: float = 0.0
    y: float = 0.0


class InputPort(BaseModel):

    name: str
    type: str
    display_name: Optional[str] = None
    description: Optional[str] = None
    required: bool = True
    multiple: bool = False
    min_connections: Optional[int] = None


class OutputPort(BaseModel):

    name: str
    type: str
    display_name: Optional[str] = None
    description: Optional[str] = None
    fields: Optional[List[Dict[str, Any]]] = None
    example: Optional[Any] = None


SYMBOL_LIST_FIELDS: List[Dict[str, str]] = [
    {"name": "exchange", "type": "string", "description": "거래소 코드 (NASDAQ, NYSE, CME 등)"},
    {"name": "symbol", "type": "string", "description": "종목코드"},
]

OVERSEAS_STOCK_HELD_SYMBOL_FIELDS: List[Dict[str, str]] = [
    {"name": "exchange", "type": "string", "description": "거래소 영문 표시명 (NASDAQ/NYSE/AMEX)"},
    {"name": "exchange_code", "type": "string", "description": "LS 거래소 코드 (81=NYSE/AMEX, 82=NASDAQ) — 구독·주문용"},
    {"name": "symbol", "type": "string", "description": "종목코드"},
]

SCREENER_SYMBOL_FIELDS: List[Dict[str, str]] = [
    {"name": "exchange", "type": "string", "description": "거래소 코드"},
    {"name": "symbol", "type": "string", "description": "종목코드"},
    {"name": "name", "type": "string", "description": "종목명 (상류 종목 리스트가 줬거나 yfinance 조회로 채움)"},
    {"name": "market", "type": "string", "description": "시장 구분 (상류가 준 값 통과 — 예: KOSPI/KOSDAQ)"},
    {"name": "price", "type": "number", "description": "현재가 (필터 시점)"},
    {"name": "market_cap", "type": "number", "description": "시가총액"},
    {"name": "volume", "type": "number", "description": "거래량"},
    {"name": "sector", "type": "string", "description": "섹터 (yfinance 분기에서만 채워짐 — LS 분기는 빈 문자열)"},
]

MARKET_UNIVERSE_SYMBOL_FIELDS: List[Dict[str, str]] = [
    {"name": "exchange", "type": "string", "description": "거래소 코드"},
    {"name": "symbol", "type": "string", "description": "종목코드"},
    {"name": "name", "type": "string", "description": "종목명"},
]

OVERSEAS_STOCK_SYMBOL_QUERY_FIELDS: List[Dict[str, str]] = [
    {"name": "exchange", "type": "string", "description": "거래소 이름 (NASDAQ, NYSE 등)"},
    {"name": "exchange_code", "type": "string", "description": "LS 거래소 코드"},
    {"name": "symbol", "type": "string", "description": "종목코드"},
    {"name": "name", "type": "string", "description": "종목명 (한글 우선, 없으면 영문)"},
    {"name": "isin", "type": "string", "description": "ISIN 코드"},
    {"name": "price", "type": "number", "description": "전일 종가"},
    {"name": "market_cap", "type": "number", "description": "시가총액"},
    {"name": "shares_outstanding", "type": "number", "description": "상장 주식 수"},
    {"name": "currency", "type": "string", "description": "통화 코드"},
    {"name": "suspend", "type": "string", "description": "거래정지 여부 (Y/N)"},
    {"name": "sellonly", "type": "string", "description": "매도전용 여부 (Y/N)"},
]

KOREA_STOCK_SYMBOL_QUERY_FIELDS: List[Dict[str, str]] = [
    {"name": "exchange", "type": "string", "description": "거래소 코드 (항상 KRX)"},
    {"name": "market", "type": "string", "description": "시장 구분 (KOSPI / KOSDAQ)"},
    {"name": "symbol", "type": "string", "description": "종목코드 (6자리)"},
    {"name": "name", "type": "string", "description": "종목명"},
    {"name": "is_etf", "type": "boolean", "description": "ETF 여부"},
    {"name": "product", "type": "string", "description": "상품 구분 (항상 korea_stock)"},
]

KOREA_STOCK_RANKING_FIELDS: List[Dict[str, str]] = [
    {"name": "rank", "type": "integer", "description": "1-based rank in this result"},
    {"name": "symbol", "type": "string", "description": "6-digit KRX code (shcode)"},
    {"name": "exchange", "type": "string", "description": "Always KRX"},
    {"name": "market", "type": "string", "description": "KOSPI/KOSDAQ when the request named a market; null for market=all"},
    {"name": "name", "type": "string", "description": "Issue name (hname)"},
    {"name": "price", "type": "number", "description": "Current price"},
    {"name": "open", "type": "number", "description": "Session open (t1441 only; null otherwise)"},
    {"name": "high", "type": "number", "description": "Session high (t1441 only; null otherwise)"},
    {"name": "low", "type": "number", "description": "Session low (t1441 only; null otherwise)"},
    {"name": "sign", "type": "string", "description": "Raw LS direction code (1 upper limit, 2 up, 3 unchanged, 4 lower limit, 5 down)"},
    {"name": "change", "type": "number", "description": "Change vs previous close, signed from the sign code"},
    {"name": "change_pct", "type": "number", "description": "Change percent vs previous close, signed from the sign code"},
    {"name": "volume", "type": "number", "description": "Cumulative volume (shares)"},
    {"name": "trading_value", "type": "number", "description": "Trading value as returned (t1441/t1463; null otherwise)"},
    {"name": "trading_value_unit", "type": "string", "description": "as_returned (t1441) or KRW_million (t1463); null when trading_value is null"},
    {"name": "market_cap", "type": "number", "description": "Market capitalisation as returned (t1441/t1463/t1444; null for t1452)"},
    {"name": "market_cap_unit", "type": "string", "description": "as_returned (t1441), KRW_million (t1463) or KRW_100million (t1444); null when market_cap is null"},
    {"name": "product", "type": "string", "description": "Always korea_stock"},
    {"name": "source_tr", "type": "string", "description": "LS TR that produced the row (t1441/t1452/t1463/t1444)"},
]

KOREA_STOCK_RANKING_SYMBOL_FIELDS: List[Dict[str, str]] = [
    {"name": "exchange", "type": "string", "description": "Always KRX"},
    {"name": "market", "type": "string", "description": "KOSPI/KOSDAQ when the request named a market; absent for market=all"},
    {"name": "symbol", "type": "string", "description": "6-digit KRX code"},
    {"name": "name", "type": "string", "description": "Issue name"},
    {"name": "product", "type": "string", "description": "Always korea_stock"},
]

OVERSEAS_STOCK_RANKING_FIELDS: List[Dict[str, str]] = [
    {"name": "rank", "type": "integer", "description": "1-based rank in this result"},
    {"name": "symbol", "type": "string", "description": "Ticker symbol"},
    {"name": "exchange", "type": "string", "description": "NYSE or NASDAQ from the LS key symbol prefix (81/82); null when unavailable"},
    {"name": "exchange_source", "type": "string", "description": "keysymbol when derived from the LS key symbol, otherwise unavailable"},
    {"name": "name", "type": "string", "description": "Korean issue name (korname)"},
    {"name": "exchange_name", "type": "string", "description": "LS exchange label and symbol as returned (exsymbol, e.g. '나스닥 AEHL')"},
    {"name": "keysymbol", "type": "string", "description": "LS key symbol as returned"},
    {"name": "price", "type": "number", "description": "Current price"},
    {"name": "sign", "type": "string", "description": "Raw LS direction code"},
    {"name": "change", "type": "number", "description": "Change vs previous close, signed from the sign code"},
    {"name": "change_pct", "type": "number", "description": "Change percent vs previous close, signed from the sign code"},
    {"name": "volume", "type": "number", "description": "Volume"},
    {"name": "trading_value", "type": "number", "description": "Trading value as returned by LS (unit not declared)"},
    {"name": "trading_value_unit", "type": "string", "description": "as_returned; null when trading_value is null"},
    {"name": "turnover", "type": "number", "description": "Turnover as returned by LS"},
    {"name": "market_cap", "type": "number", "description": "Market capitalisation as returned by LS (unit not declared)"},
    {"name": "market_cap_unit", "type": "string", "description": "as_returned; null when market_cap is null"},
    {"name": "high_52w", "type": "number", "description": "52-week high"},
    {"name": "low_52w", "type": "number", "description": "52-week low"},
    {"name": "product", "type": "string", "description": "Always overseas_stock"},
    {"name": "source_tr", "type": "string", "description": "Always g3112"},
]

OVERSEAS_STOCK_RANKING_SYMBOL_FIELDS: List[Dict[str, str]] = [
    {"name": "exchange", "type": "string", "description": "NYSE or NASDAQ"},
    {"name": "symbol", "type": "string", "description": "Ticker symbol"},
    {"name": "name", "type": "string", "description": "Korean issue name"},
    {"name": "product", "type": "string", "description": "Always overseas_stock"},
]

OVERSEAS_FUTURES_SYMBOL_QUERY_FIELDS: List[Dict[str, str]] = [
    {"name": "exchange", "type": "string", "description": "거래소 코드 (CME, HKEX 등 — 주문에 쓰는 값)"},
    {"name": "exchange_code", "type": "string", "description": "LS 거래소 코드 (exchange 와 동일)"},
    {"name": "exchange_name", "type": "string", "description": "거래소 한글명 (표시용 — 주문에 쓰면 안 된다)"},
    {"name": "symbol", "type": "string", "description": "종목코드 (월물 포함)"},
    {"name": "name", "type": "string", "description": "종목명"},
    {"name": "base_product", "type": "string", "description": "기초상품 코드 (예: ES)"},
    {"name": "base_product_name", "type": "string", "description": "기초상품명"},
    {"name": "currency", "type": "string", "description": "통화 코드"},
    {"name": "contract_month", "type": "string", "description": "월물 (YYYYMM)"},
]

PARTIAL_FAILURE_FIELDS: List[Dict[str, str]] = [
    {"name": "_partial_failure", "type": "boolean", "description": "True when one or more balance fields could not be fetched."},
    {"name": "_failure_codes", "type": "list", "description": "TR codes that failed (e.g. ['COSOQ02701'])."},
    {"name": "_failure_reason", "type": "string", "description": "Human-readable reason for the partial failure."},
]

OVERSEAS_STOCK_BALANCE_FIELDS: List[Dict[str, str]] = [
    {"name": "total_pnl_rate", "type": "number", "description": "수익률 (%)"},
    {"name": "cash_krw", "type": "number", "description": "원화예수금"},
    {"name": "stock_eval_krw", "type": "number", "description": "주식환산평가금액"},
    {"name": "total_eval_krw", "type": "number", "description": "원화평가합계"},
    {"name": "total_pnl_krw", "type": "number", "description": "환산평가손익"},
    {"name": "orderable_amount", "type": "number", "description": "외화주문가능금액 (USD)"},
    {"name": "foreign_cash", "type": "number", "description": "외화예수금 (USD)"},
    {"name": "exchange_rate", "type": "number", "description": "기준환율"},
    *PARTIAL_FAILURE_FIELDS,
]

OVERSEAS_FUTURES_BALANCE_FIELDS: List[Dict[str, str]] = [
    {"name": "deposit", "type": "number", "description": "예수금"},
    {"name": "orderable_amount", "type": "number", "description": "USD 주문가능금액 (다른 통화는 by_currency)"},
    {"name": "total_orderable", "type": "number", "description": "통화별 주문가능금액 단순 합산 (여러 통화면 단위가 섞임)"},
    {"name": "margin", "type": "number", "description": "위탁증거금"},
    {"name": "maintenance_margin", "type": "number", "description": "유지증거금"},
    {"name": "margin_call_rate", "type": "number", "description": "마진콜율 (%)"},
    {"name": "total_eval", "type": "number", "description": "평가예탁총금액"},
    {"name": "settlement_pnl", "type": "number", "description": "청산손익"},
    *PARTIAL_FAILURE_FIELDS,
]

OVERSEAS_STOCK_REAL_BALANCE_FIELDS: List[Dict[str, str]] = [
    {"name": "total", "type": "number", "description": "총 예수금"},
    {"name": "available", "type": "number", "description": "매수 가능 금액"},
    {"name": "currency", "type": "string", "description": "통화 코드 (USD 등)"},
]

OVERSEAS_FUTURES_REAL_BALANCE_FIELDS: List[Dict[str, str]] = [
    {"name": "total", "type": "number", "description": "총 예수금"},
    {"name": "available", "type": "number", "description": "매수 가능 금액"},
    {"name": "currency", "type": "string", "description": "통화 코드 (USD 등)"},
]

KOREA_STOCK_BALANCE_FIELDS: List[Dict[str, str]] = [
    {"name": "cash", "type": "number", "description": "예수금"},
    {"name": "total_eval", "type": "number", "description": "총평가금액"},
    {"name": "stock_eval", "type": "number", "description": "주식평가금액"},
    {"name": "total_pnl", "type": "number", "description": "평가손익합계"},
    {"name": "total_pnl_rate", "type": "number", "description": "수익률 (%)"},
    {"name": "orderable_amount", "type": "number", "description": "주문가능금액"},
    *PARTIAL_FAILURE_FIELDS,
]

KOREA_STOCK_REAL_BALANCE_FIELDS: List[Dict[str, str]] = [
    {"name": "total", "type": "number", "description": "총 예수금"},
    {"name": "available", "type": "number", "description": "매수 가능 금액"},
]

KOREA_STOCK_PRICE_DATA_FIELDS: List[Dict[str, str]] = [
    {"name": "symbol", "type": "string", "description": "종목코드 (6자리)"},
    {"name": "exchange", "type": "string", "description": "거래소 코드 (KRX)"},
    {"name": "name", "type": "string", "description": "종목명"},
    {"name": "price", "type": "number", "description": "현재가 (원)"},
    {"name": "change", "type": "number", "description": "전일대비 (하락이면 음수)"},
    {"name": "change_pct", "type": "number", "description": "등락률 (%)"},
    {"name": "volume", "type": "number", "description": "거래량"},
    {"name": "open", "type": "number", "description": "시가"},
    {"name": "high", "type": "number", "description": "고가"},
    {"name": "low", "type": "number", "description": "저가"},
    {"name": "close", "type": "number", "description": "종가 (현재가와 동일)"},
    {"name": "per", "type": "number", "description": "PER"},
    {"name": "pbr", "type": "number", "description": "PBR"},
]

KOREA_STOCK_FUNDAMENTAL_FIELDS: List[Dict[str, str]] = [
    {"name": "symbol", "type": "string", "description": "종목코드"},
    {"name": "name", "type": "string", "description": "종목명"},
    {"name": "current_price", "type": "number", "description": "현재가"},
    {"name": "volume", "type": "number", "description": "거래량"},
    {"name": "change_percent", "type": "number", "description": "등락률 (%)"},
    {"name": "per", "type": "number", "description": "PER"},
    {"name": "eps", "type": "number", "description": "EPS"},
    {"name": "pbr", "type": "number", "description": "PBR"},
    {"name": "market_cap", "type": "number", "description": "시가총액 (억원)"},
    {"name": "shares_outstanding", "type": "number", "description": "상장주식수"},
    {"name": "high_52w", "type": "number", "description": "52주 최고가"},
    {"name": "low_52w", "type": "number", "description": "52주 최저가"},
    {"name": "industry", "type": "string", "description": "업종명"},
]


OVERSEAS_STOCK_POSITION_FIELDS: List[Dict[str, str]] = [
    {"name": "exchange", "type": "string", "description": "거래소 영문 표시명 (NASDAQ/NYSE/AMEX)"},
    {"name": "exchange_code", "type": "string", "description": "LS 거래소 코드 (81/82) — 구독·주문용"},
    {"name": "symbol", "type": "string", "description": "종목코드"},
    {"name": "name", "type": "string", "description": "종목명"},
    {"name": "qty", "type": "number", "description": "보유 수량"},
    {"name": "quantity", "type": "number", "description": "보유 수량 (주문 노드 호환 별칭)"},
    {"name": "sellable_qty", "type": "number", "description": "Observed COSOQ00201 sellable quantity; null when the broker field is absent"},
    {"name": "direction", "type": "string", "description": "포지션 방향 (주식은 항상 long)"},
    {"name": "close_side", "type": "string", "description": "청산 주문 방향 (주식은 항상 sell)"},
    {"name": "avg_price", "type": "number", "description": "평균 매입가"},
    {"name": "current_price", "type": "number", "description": "현재가"},
    {"name": "pnl_amount", "type": "number", "description": "평가 손익 (금액)"},
    {"name": "pnl_rate", "type": "number", "description": "수익률 (%)"},
    {"name": "eval_amount", "type": "number", "description": "평가 금액"},
    {"name": "purchase_amount", "type": "number", "description": "매입 금액"},
    {"name": "currency", "type": "string", "description": "통화 코드"},
    {"name": "market", "type": "string", "description": "시장 구분명"},
]

KOREA_STOCK_POSITION_FIELDS: List[Dict[str, str]] = [
    {"name": "exchange", "type": "string", "description": "거래소 코드 (항상 KRX)"},
    {"name": "symbol", "type": "string", "description": "종목코드"},
    {"name": "name", "type": "string", "description": "종목명"},
    {"name": "quantity", "type": "number", "description": "보유 수량"},
    {"name": "price", "type": "number", "description": "현재가 (주문 노드 호환 별칭)"},
    {"name": "avg_price", "type": "number", "description": "평균 매입가"},
    {"name": "current_price", "type": "number", "description": "현재가"},
    {"name": "pnl_amount", "type": "number", "description": "평가 손익 (금액)"},
    {"name": "pnl_rate", "type": "number", "description": "수익률 (%)"},
    {"name": "sellable_qty", "type": "number", "description": "매도 가능 수량"},
    {"name": "eval_amount", "type": "number", "description": "평가 금액"},
    {"name": "product", "type": "string", "description": "상품 구분 (항상 korea_stock)"},
    {"name": "symbol_name", "type": "string", "description": "Observed instrument name; name alias uses the same value"},
    {"name": "currency", "type": "string", "description": "Valuation currency: KRW"},
    {"name": "buy_price", "type": "number", "description": "Observed average acquisition price; null when unavailable"},
    {"name": "average_price", "type": "number", "description": "Observed average acquisition price; null when unavailable"},
    {"name": "acquisition_amount", "type": "number", "description": "Observed acquisition amount; null when unavailable"},
    {"name": "purchase_amount", "type": "number", "description": "Acquisition amount alias; null when unavailable"},
    {"name": "pnl_rate_basis", "type": "string", "description": "Broker average cost basis, commission excluded"},
    {"name": "pnl_rate_status", "type": "string", "description": "available or unavailable; missing evidence is not zero return"},
    {"name": "pnl_status", "type": "string", "description": "available or unavailable"},
    {"name": "pnl_unavailable_reason", "type": "string", "description": "Missing P&L evidence reason; null when available"},
    {"name": "cost_basis", "type": "string", "description": "Broker average cost basis, commission excluded"},
    {"name": "cost_status", "type": "string", "description": "available or unavailable"},
    {"name": "cost_unavailable_reason", "type": "string", "description": "Missing acquisition evidence reason; null when available"},
    {"name": "observed_at", "type": "string", "description": "UTC ISO observation timestamp"},
]

OVERSEAS_FUTURES_POSITION_FIELDS: List[Dict[str, str]] = [
    {"name": "exchange", "type": "string", "description": "거래소 코드"},
    {"name": "symbol", "type": "string", "description": "종목코드 (월물 포함)"},
    {"name": "name", "type": "string", "description": "종목명"},
    {"name": "direction", "type": "string", "description": "포지션 방향 (long / short)"},
    {"name": "close_side", "type": "string", "description": "청산 주문 방향 (sell / buy)"},
    {"name": "quantity", "type": "number", "description": "보유 계약 수"},
    {"name": "price", "type": "number", "description": "현재가 (주문 노드 호환 별칭)"},
    {"name": "entry_price", "type": "number", "description": "진입 가격"},
    {"name": "current_price", "type": "number", "description": "현재가"},
    {"name": "pnl_amount", "type": "number", "description": "평가 손익 (금액)"},
    {"name": "pnl_rate", "type": "number", "description": "명목가 대비 수익률 (%) — 진입가/현재가로 산출 (승수 무관)"},
    {"name": "currency", "type": "string", "description": "통화 코드"},
    {"name": "pnl_status", "type": "string", "description": "손익 산출 가능 여부 (available / unavailable)"},
    {"name": "pnl_basis", "type": "string", "description": "손익 산출 근거 (예: estimated_gross_price_change)"},
    {"name": "pnl_currency", "type": "string", "description": "손익 금액의 통화 코드"},
    {"name": "pnl_unavailable_reason", "type": "string", "description": "손익을 못 낸 사유 (pnl_status=unavailable 일 때)"},
    {"name": "broker_pnl_amount", "type": "number", "description": "증권사가 보고한 평가손익 원문 (검증 전 값)"},
    {"name": "broker_pnl_basis", "type": "string", "description": "증권사 보고 손익의 근거 표기 (예: broker_reported_unconfirmed)"},
]

OVERSEAS_STOCK_REAL_POSITION_FIELDS: List[Dict[str, str]] = [
    {"name": "exchange", "type": "string", "description": "거래소 영문 표시명 (NASDAQ/NYSE/AMEX)"},
    {"name": "exchange_code", "type": "string", "description": "LS 거래소 코드 (81/82) — 구독·주문용"},
    {"name": "market_code", "type": "string", "description": "LS 시장 코드 (후속: exchange_code 로 수렴/제거)"},
    {"name": "symbol", "type": "string", "description": "종목코드"},
    {"name": "name", "type": "string", "description": "종목명"},
    {"name": "qty", "type": "number", "description": "보유 수량"},
    {"name": "quantity", "type": "number", "description": "보유 수량 (주문 노드 호환 별칭)"},
    {"name": "price", "type": "number", "description": "현재가 (주문 노드 호환 별칭)"},
    {"name": "avg_price", "type": "number", "description": "평균 매입가"},
    {"name": "current_price", "type": "number", "description": "현재가"},
    {"name": "pnl_amount", "type": "number", "description": "평가 손익 (금액)"},
    {"name": "pnl_rate", "type": "number", "description": "수익률 (%)"},
    {"name": "eval_amount", "type": "number", "description": "평가 금액"},
    {"name": "currency", "type": "string", "description": "통화 코드"},
    {"name": "product", "type": "string", "description": "상품 구분 (항상 overseas_stock)"},
]

KOREA_STOCK_REAL_POSITION_FIELDS: List[Dict[str, str]] = [
    {"name": "exchange", "type": "string", "description": "거래소 코드 (항상 KRX)"},
    {"name": "market_code", "type": "string", "description": "시장 구분 코드"},
    {"name": "symbol", "type": "string", "description": "종목코드"},
    {"name": "name", "type": "string", "description": "종목명"},
    {"name": "qty", "type": "number", "description": "보유 수량"},
    {"name": "quantity", "type": "number", "description": "보유 수량 (주문 노드 호환 별칭)"},
    {"name": "price", "type": "number", "description": "현재가 (주문 노드 호환 별칭)"},
    {"name": "avg_price", "type": "number", "description": "평균 매입가"},
    {"name": "current_price", "type": "number", "description": "현재가"},
    {"name": "pnl_amount", "type": "number", "description": "평가 손익 (금액)"},
    {"name": "pnl_rate", "type": "number", "description": "수익률 (%)"},
    {"name": "eval_amount", "type": "number", "description": "평가 금액"},
    {"name": "currency", "type": "string", "description": "통화 코드 (항상 KRW)"},
    {"name": "product", "type": "string", "description": "상품 구분 (항상 korea_stock)"},
]

OVERSEAS_FUTURES_REAL_POSITION_FIELDS: List[Dict[str, str]] = [
    {"name": "exchange", "type": "string", "description": "거래소 코드"},
    {"name": "symbol", "type": "string", "description": "종목코드 (월물 포함)"},
    {"name": "name", "type": "string", "description": "종목명"},
    {"name": "direction", "type": "string", "description": "포지션 방향 (long / short)"},
    {"name": "close_side", "type": "string", "description": "청산 주문 방향 (sell / buy)"},
    {"name": "qty", "type": "number", "description": "보유 계약 수"},
    {"name": "quantity", "type": "number", "description": "보유 계약 수 (주문 노드 호환 별칭)"},
    {"name": "price", "type": "number", "description": "현재가 (주문 노드 호환 별칭)"},
    {"name": "entry_price", "type": "number", "description": "진입 가격"},
    {"name": "current_price", "type": "number", "description": "현재가"},
    {"name": "pnl_amount", "type": "number", "description": "평가 손익 (금액)"},
    {"name": "pnl_rate", "type": "number", "description": "수익률 (%)"},
    {"name": "currency", "type": "string", "description": "통화 코드"},
    {"name": "product", "type": "string", "description": "상품 구분 (항상 overseas_futures)"},
    {"name": "pnl_status", "type": "string", "description": "손익 산출 가능 여부 (available / unavailable)"},
    {"name": "pnl_basis", "type": "string", "description": "손익 산출 근거 (예: estimated_gross_price_change)"},
    {"name": "pnl_currency", "type": "string", "description": "손익 금액의 통화 코드"},
    {"name": "pnl_unavailable_reason", "type": "string", "description": "손익을 못 낸 사유 (pnl_status=unavailable 일 때)"},
    {"name": "broker_pnl_amount", "type": "number", "description": "증권사가 보고한 평가손익 원문 (검증 전 값)"},
    {"name": "broker_pnl_basis", "type": "string", "description": "증권사 보고 손익의 근거 표기 (예: broker_reported_unconfirmed)"},
]

ORDER_RESULT_FIELDS: List[Dict[str, str]] = [
    {"name": "order_id", "type": "string", "description": "주문번호"},
    {"name": "exchange", "type": "string", "description": "거래소 코드"},
    {"name": "symbol", "type": "string", "description": "종목코드"},
    {"name": "side", "type": "string", "description": "매매구분 (buy/sell)"},
    {"name": "quantity", "type": "number", "description": "주문수량"},
    {"name": "price", "type": "number", "description": "주문가격"},
    {"name": "status", "type": "string", "description": "주문 상태"},
]

PRICE_DATA_FIELDS: List[Dict[str, str]] = [
    {"name": "symbol", "type": "string", "description": "종목코드"},
    {"name": "exchange", "type": "string", "description": "거래소 코드"},
    {"name": "price", "type": "number", "description": "현재가"},
    {"name": "change", "type": "number", "description": "전일대비 (하락이면 음수)"},
    {"name": "change_pct", "type": "number", "description": "등락률 (%)"},
    {"name": "volume", "type": "number", "description": "거래량"},
    {"name": "open", "type": "number", "description": "시가"},
    {"name": "high", "type": "number", "description": "고가"},
    {"name": "low", "type": "number", "description": "저가"},
    {"name": "close", "type": "number", "description": "종가 (현재가와 동일)"},
    {"name": "per", "type": "number", "description": "PER (주가수익비율)"},
    {"name": "eps", "type": "number", "description": "EPS (주당순이익)"},
]

OVERSEAS_FUTURES_PRICE_DATA_FIELDS: List[Dict[str, str]] = [
    {"name": "symbol", "type": "string", "description": "종목코드 (월물 심볼)"},
    {"name": "exchange", "type": "string", "description": "거래소 코드"},
    {"name": "symbol_name", "type": "string", "description": "종목명"},
    {"name": "price", "type": "number", "description": "현재가"},
    {"name": "change", "type": "number", "description": "전일대비 (하락이면 음수)"},
    {"name": "change_pct", "type": "number", "description": "등락률 (%)"},
    {"name": "volume", "type": "number", "description": "거래량"},
    {"name": "open", "type": "number", "description": "시가"},
    {"name": "high", "type": "number", "description": "고가"},
    {"name": "low", "type": "number", "description": "저가"},
    {"name": "close", "type": "number", "description": "종가 (현재가와 동일)"},
]

FUNDAMENTAL_DATA_FIELDS: List[Dict[str, str]] = [
    {"name": "exchange", "type": "string", "description": "거래소 코드"},
    {"name": "symbol", "type": "string", "description": "종목코드"},
    {"name": "name", "type": "string", "description": "영문 종목명"},
    {"name": "industry", "type": "string", "description": "업종명"},
    {"name": "nation", "type": "string", "description": "국가명"},
    {"name": "exchange_name", "type": "string", "description": "거래소명"},
    {"name": "current_price", "type": "number", "description": "현재가"},
    {"name": "volume", "type": "number", "description": "거래량"},
    {"name": "change_percent", "type": "number", "description": "등락률 (%)"},
    {"name": "per", "type": "number", "description": "PER (주가수익비율)"},
    {"name": "eps", "type": "number", "description": "EPS (주당순이익)"},
    {"name": "market_cap", "type": "number", "description": "시가총액"},
    {"name": "shares_outstanding", "type": "number", "description": "발행주식수"},
    {"name": "high_52w", "type": "number", "description": "52주 최고가"},
    {"name": "low_52w", "type": "number", "description": "52주 최저가"},
    {"name": "exchange_rate", "type": "number", "description": "환율"},
]

HISTORICAL_DATA_FIELDS: List[Dict[str, str]] = [
    {"name": "date", "type": "string", "description": "날짜 (YYYYMMDD)"},
    {"name": "open", "type": "number", "description": "시가"},
    {"name": "high", "type": "number", "description": "고가"},
    {"name": "low", "type": "number", "description": "저가"},
    {"name": "close", "type": "number", "description": "종가"},
    {"name": "volume", "type": "number", "description": "거래량"},
]

HISTORICAL_VALUE_FIELDS: List[Dict[str, str]] = [
    {"name": "symbol", "type": "string", "description": "종목코드"},
    {"name": "exchange", "type": "string", "description": "거래소 코드"},
    {"name": "time_series", "type": "array", "description": "OHLCV 바 배열"},
]

ORDER_LIST_FIELDS: List[Dict[str, str]] = [
    {"name": "order_id", "type": "string", "description": "주문번호"},
    {"name": "exchange", "type": "string", "description": "거래소 코드"},
    {"name": "symbol", "type": "string", "description": "종목코드"},
    {"name": "side", "type": "string", "description": "매매구분 (buy/sell)"},
    {"name": "order_type", "type": "string", "description": "주문유형 (market/limit)"},
    {"name": "quantity", "type": "number", "description": "주문수량"},
    {"name": "price", "type": "number", "description": "주문가격"},
    {"name": "status", "type": "string", "description": "주문 상태"},
]

OPEN_ORDER_FIELDS: List[Dict[str, str]] = [
    {"name": "order_id", "type": "string", "description": "주문번호"},
    {"name": "exchange", "type": "string", "description": "거래소 코드"},
    {"name": "symbol", "type": "string", "description": "종목코드"},
    {"name": "name", "type": "string", "description": "종목명"},
    {"name": "side", "type": "string", "description": "매매구분 (buy/sell)"},
    {"name": "order_type", "type": "string", "description": "주문유형 (market/limit)"},
    {"name": "quantity", "type": "number", "description": "주문수량"},
    {"name": "filled_quantity", "type": "number", "description": "체결수량"},
    {"name": "remaining_quantity", "type": "number", "description": "미체결수량"},
    {"name": "price", "type": "number", "description": "주문가격"},
    {"name": "order_time", "type": "string", "description": "주문시각"},
]

ORDER_EVENT_FIELDS: List[Dict[str, str]] = [
    {"name": "order_id", "type": "string", "description": "주문번호"},
    {"name": "exchange", "type": "string", "description": "거래소 코드"},
    {"name": "symbol", "type": "string", "description": "종목코드"},
    {"name": "side", "type": "string", "description": "매매구분"},
    {"name": "quantity", "type": "number", "description": "주문수량"},
    {"name": "filled_quantity", "type": "number", "description": "체결수량"},
    {"name": "price", "type": "number", "description": "주문가격"},
    {"name": "filled_price", "type": "number", "description": "체결가격"},
    {"name": "event_type", "type": "string", "description": "이벤트 유형"},
    {"name": "timestamp", "type": "string", "description": "이벤트 시각"},
]

OHLCV_DATA_FIELDS: List[Dict[str, str]] = [
    {"name": "date", "type": "string", "description": "봉 일자 (YYYYMMDD)"},
    {"name": "open", "type": "number", "description": "시가"},
    {"name": "high", "type": "number", "description": "고가"},
    {"name": "low", "type": "number", "description": "저가"},
    {"name": "close", "type": "number", "description": "종가 (= 최근 체결가)"},
    {"name": "volume", "type": "number", "description": "거래량"},
]

OVERSEAS_FUTURES_TRADE_FIELDS: List[Dict[str, str]] = [
    {"name": "symbol", "type": "string", "description": "종목코드 (contract code, e.g. ESZ26)"},
    {"name": "exchange", "type": "string", "description": "거래소 (CME/EUREX/SGX/HKEX)"},
    {"name": "price", "type": "number", "description": "체결가 (curpr, float)"},
    {"name": "price_raw", "type": "string", "description": "체결가 원문 문자열 (LS curpr, 스케일 보존)"},
    {"name": "quantity", "type": "number", "description": "건별 체결수량 (trdq) — 이 틱 한 건의 수량"},
    {"name": "side", "type": "string", "description": "LS 체결구분 기준 매수/매도 (buy/sell/unknown). 확정 주도 아님"},
    {"name": "side_basis", "type": "string", "description": "side 산출 근거 — 항상 'ls_trade_classifier'"},
    {"name": "cgubun_raw", "type": "string", "description": "LS 체결구분 원문 (+/-/기타)"},
    {"name": "cum_volume", "type": "number", "description": "세션 누적 체결수량 (totq) — 참고용, 건별 아님"},
    {"name": "trade_time", "type": "string", "description": "현지 체결시각 HHMMSS (trdtm)"},
    {"name": "trade_time_kor", "type": "string", "description": "한국 체결시각 HHMMSS (kortm)"},
    {"name": "session_date", "type": "string", "description": "거래일 YYYYMMDD (OVC ovsmkend, 비면 ovsdate) — 세션 키. 매일 재개장 때 바뀐다"},
    {"name": "observed_at", "type": "string", "description": "수신 시각 (UTC ISO) — '보기 시작' 근거"},
    {"name": "seq", "type": "integer", "description": "노드별 단조 증가 관측 번호 (중복 가산 방지 커서)"},
]

OVERSEAS_FUTURES_ORDERBOOK_FIELDS: List[Dict[str, str]] = [
    {"name": "symbol", "type": "string", "description": "종목코드"},
    {"name": "exchange", "type": "string", "description": "거래소"},
    {"name": "bids", "type": "array", "description": "매수호가 5단계 [{price, remain, count}] (1호가부터)"},
    {"name": "asks", "type": "array", "description": "매도호가 5단계 [{price, remain, count}] (1호가부터)"},
    {"name": "tot_bid_remain", "type": "number", "description": "매수호가 총잔량 (totbidrem)"},
    {"name": "tot_offer_remain", "type": "number", "description": "매도호가 총잔량 (totofferrem)"},
    {"name": "tot_bid_count", "type": "number", "description": "매수호가 총건수 (totbidcnt)"},
    {"name": "tot_offer_count", "type": "number", "description": "매도호가 총건수 (totoffercnt)"},
    {"name": "quote_time", "type": "string", "description": "호가시각 (hotime)"},
    {"name": "observed_at", "type": "string", "description": "수신 시각 (UTC ISO)"},
]

OVERSEAS_FUTURES_CVD_FIELDS: List[Dict[str, str]] = [
    {"name": "symbol", "type": "string", "description": "종목코드"},
    {"name": "cvd", "type": "number", "description": "누적 체결 델타 = Σ(buy qty) − Σ(sell qty), 보기 시작부터"},
    {"name": "buy_volume", "type": "number", "description": "매수(공격) 누적 체결수량, 보기 시작부터"},
    {"name": "sell_volume", "type": "number", "description": "매도(공격) 누적 체결수량, 보기 시작부터"},
    {"name": "trade_count", "type": "integer", "description": "집계에 들어간 체결 건수"},
    {"name": "since", "type": "string", "description": "보기 시작 시각 (첫 관측 체결의 observed_at, UTC ISO)"},
    {"name": "side_basis", "type": "string", "description": "side 근거 — 'ls_trade_classifier' (확정 주도 아님)"},
    {"name": "session_date", "type": "string", "description": "현재 세션 거래일 (OVC ovsmkend)"},
    {"name": "scope", "type": "object", "description": "window_minutes 설정 시만: 집계 구간 {mode:'rolling_minutes', minutes, from, to}. 미설정(세션 누적)이면 없음"},
]

OVERSEAS_FUTURES_IMBALANCE_FIELDS: List[Dict[str, str]] = [
    {"name": "symbol", "type": "string", "description": "종목코드"},
    {"name": "bid_remain_top", "type": "number", "description": "최우선 매수호가 잔량 (bidrem1)"},
    {"name": "ask_remain_top", "type": "number", "description": "최우선 매도호가 잔량 (offerrem1)"},
    {"name": "bid_remain_total", "type": "number", "description": "매수호가 총잔량 (totbidrem)"},
    {"name": "ask_remain_total", "type": "number", "description": "매도호가 총잔량 (totofferrem)"},
    {"name": "ratio", "type": "number", "description": "매수/매도 총잔량 비율 (bid_total / ask_total)"},
    {"name": "tilt", "type": "string", "description": "쏠림 방향 bid/ask/balanced"},
    {"name": "basis", "type": "string", "description": "근거 — 'ls_orderbook_5level'"},
    {"name": "since", "type": "string", "description": "보기 시작 시각"},
]

OVERSEAS_FUTURES_FOOTPRINT_FIELDS: List[Dict[str, str]] = [
    {"name": "symbol", "type": "string", "description": "종목코드"},
    {"name": "buckets", "type": "array", "description": "가격버킷별 [{price, buy_qty, sell_qty, delta}] (가격 오름차순)"},
    {"name": "tick_size_used", "type": "number", "description": "버킷 산출에 쓴 tick_size (없으면 null)"},
    {"name": "since", "type": "string", "description": "보기 시작 시각"},
    {"name": "side_basis", "type": "string", "description": "'ls_trade_classifier'"},
    {"name": "session_date", "type": "string", "description": "현재 세션 현지 거래일"},
    {"name": "scope", "type": "object", "description": "window_minutes 설정 시만: 집계 구간 {mode:'rolling_minutes', minutes, from, to}. 미설정(세션 누적)이면 없음"},
    {"name": "error", "type": "string", "description": "tick_size 미지정 등 비활성 사유 (정상이면 null)"},
]

OVERSEAS_FUTURES_VOLUME_PROFILE_FIELDS: List[Dict[str, str]] = [
    {"name": "symbol", "type": "string", "description": "종목코드"},
    {"name": "poc", "type": "number", "description": "Point of Control — 누적 거래량 최대 가격버킷 (raw)"},
    {"name": "poc_volume", "type": "number", "description": "POC 버킷의 거래량 (ratio_to_poc 의 분모)"},
    {"name": "lvn", "type": "array", "description": "Low Volume Nodes — 평활 프로파일의 지역 최소 + POC 대비 저거래. [{price, volume, ratio_to_poc}], ratio 낮은 순"},
    {"name": "hvn", "type": "array", "description": "High Volume Nodes — 평활 프로파일의 지역 최대 + POC 대비 고거래(POC 제외). [{price, volume, ratio_to_poc}], ratio 높은 순"},
    {"name": "value_area", "type": "array", "description": "총거래량 70% 포함 가격 구간 [low, high] (raw)"},
    {"name": "tick_size_used", "type": "number", "description": "버킷 산출에 쓴 tick_size (없으면 null)"},
    {"name": "lvn_ratio", "type": "number", "description": "LVN 판정에 쓴 POC 대비 상한 비율 (쓴 값 echo)"},
    {"name": "hvn_ratio", "type": "number", "description": "HVN 판정에 쓴 POC 대비 하한 비율 (쓴 값 echo)"},
    {"name": "max_nodes", "type": "integer", "description": "LVN/HVN 각각 최대 반환 개수 (쓴 값 echo)"},
    {"name": "since", "type": "string", "description": "보기 시작 시각"},
    {"name": "scope", "type": "object", "description": "profile_from/profile_to/profile_last_minutes/window_minutes 로 특정 구간을 쓸 때만: 실제 사용한 구간 {mode, from, to, minutes}. 세션 전체면 없음"},
    {"name": "reason", "type": "string", "description": "LVN/HVN 비활성 사유 (insufficient_buckets/no_trades/no_volume; 정상이면 null)"},
    {"name": "error", "type": "string", "description": "tick_size 미지정 등 비활성 사유 (정상이면 null)"},
]

OVERSEAS_FUTURES_TAPE_WINDOW_FIELDS: List[Dict[str, str]] = [
    {"name": "symbol", "type": "string", "description": "종목코드"},
    {"name": "mode", "type": "string", "description": "창 기준 (minutes/trades/session)"},
    {"name": "window_minutes", "type": "integer", "description": "분 단위 창일 때 적용한 분 (mode=minutes)"},
    {"name": "window_trades", "type": "integer", "description": "건수 창일 때 적용한 건수 (mode=trades)"},
    {"name": "since", "type": "string", "description": "보기 시작 시각 (첫 관측 체결 observed_at, UTC ISO)"},
    {"name": "first_at", "type": "string", "description": "창 안 가장 오래된 체결의 observed_at"},
    {"name": "last_at", "type": "string", "description": "창 안 가장 최근 체결의 observed_at"},
    {"name": "count", "type": "integer", "description": "창 안 체결 건수 (중복 제거 후)"},
    {"name": "truncated", "type": "boolean", "description": "메모리 상한(max_items) 때문에 창의 일부가 잘렸는지"},
    {"name": "dropped", "type": "integer", "description": "상한 때문에 버린 오래된 체결 건수 (누적)"},
    {"name": "session_date", "type": "string", "description": "현재 세션 거래일 (OVC ovsmkend)"},
]

OVERSEAS_FUTURES_DELTA_BAR_FIELDS: List[Dict[str, str]] = [
    {"name": "bar_start", "type": "string", "description": "봉 시작 시각 (observed_at 을 bar_minutes 로 내림, UTC ISO)"},
    {"name": "buy", "type": "number", "description": "봉 안 매수(공격) 체결수량 합"},
    {"name": "sell", "type": "number", "description": "봉 안 매도(공격) 체결수량 합"},
    {"name": "delta", "type": "number", "description": "봉 델타 = buy − sell"},
    {"name": "cvd_close", "type": "number", "description": "봉 마감 시점 누적 CVD (보기 시작부터, 세션 리셋 시 0부터)"},
    {"name": "trade_count", "type": "integer", "description": "봉 안 체결 건수"},
]

CONDITION_RESULT_FIELDS: List[Dict[str, str]] = [
    {"name": "passed", "type": "boolean", "description": "조건 충족 여부"},
    {"name": "value", "type": "number", "description": "계산된 지표 값"},
    {"name": "threshold", "type": "number", "description": "비교 기준값"},
    {"name": "direction", "type": "string", "description": "비교 방향 (above/below/cross)"},
]

EQUITY_CURVE_FIELDS: List[Dict[str, str]] = [
    {"name": "date", "type": "string", "description": "날짜"},
    {"name": "equity", "type": "number", "description": "자산 가치"},
    {"name": "drawdown", "type": "number", "description": "낙폭 (%)"},
    {"name": "returns", "type": "number", "description": "수익률"},
]

TRADE_FIELDS: List[Dict[str, str]] = [
    {"name": "date", "type": "string", "description": "거래일"},
    {"name": "exchange", "type": "string", "description": "거래소 코드"},
    {"name": "symbol", "type": "string", "description": "종목코드"},
    {"name": "side", "type": "string", "description": "매매구분"},
    {"name": "quantity", "type": "number", "description": "수량"},
    {"name": "price", "type": "number", "description": "가격"},
    {"name": "pnl", "type": "number", "description": "손익"},
]

PERFORMANCE_METRICS_FIELDS: List[Dict[str, str]] = [
    {"name": "total_return", "type": "number", "description": "총 수익률 (%)"},
    {"name": "annualized_return", "type": "number", "description": "연환산 수익률 (%)"},
    {"name": "max_drawdown", "type": "number", "description": "최대 낙폭 (%)"},
    {"name": "sharpe_ratio", "type": "number", "description": "샤프 비율"},
    {"name": "win_rate", "type": "number", "description": "승률 (%)"},
    {"name": "trade_count", "type": "integer", "description": "거래 횟수"},
]

QUANTITY_FIELDS: List[Dict[str, str]] = [
    {"name": "exchange", "type": "string", "description": "거래소 코드"},
    {"name": "symbol", "type": "string", "description": "종목코드"},
    {"name": "quantity", "type": "number", "description": "산출 수량"},
    {"name": "weight", "type": "number", "description": "비중 (%)"},
]

ALLOCATED_CAPITAL_FIELDS: List[Dict[str, str]] = [
    {"name": "strategy_id", "type": "string", "description": "전략 ID"},
    {"name": "allocated", "type": "number", "description": "배분 금액"},
    {"name": "weight", "type": "number", "description": "배분 비중 (%)"},
]


class NodeChangeNote(BaseModel):

    at: Optional[str] = Field(default=None, description="ISO 8601 timestamp of the change")
    origin: Optional[Literal["investor", "ai"]] = Field(
        default=None, description="Who made the change: the investor or the AI"
    )
    why: Optional[str] = Field(
        default=None,
        description="Free-text reason for the node's configuration (never char-truncated)",
    )
    change: Optional[str] = Field(default=None, description='What changed, e.g. "old → new"')

    model_config = ConfigDict(extra="allow")


NODE_METADATA_KEYS: frozenset = frozenset({"change_notes"})


class BaseNode(BaseModel):
    """
    모든 노드의 베이스 클래스

    Attributes:
        id: 노드 고유 ID (워크플로우 내에서 유일)
        type: 노드 타입 (클래스명)
        category: 노드 카테고리
        position: 클라이언트 UI용 위치 (선택적)
        config: 노드별 설정
        description: 노드 설명
        change_notes: 노드 변경 사유 메타데이터 (실행/식별 무관)
    """

    id: str = Field(..., description="노드 고유 ID")
    type: str = Field(..., description="노드 타입")
    category: NodeCategory = Field(..., description="노드 카테고리")
    position: Optional[Position] = Field(
        default=None, description="클라이언트 UI용 노드 위치"
    )
    config: Dict[str, Any] = Field(default_factory=dict, description="노드 설정")
    description: Optional[str] = Field(default=None, description="노드 설명")

    change_notes: Optional[List[NodeChangeNote]] = Field(
        default=None,
        description=(
            "Metadata-only change log: why this node is configured as it is. "
            "Never executed. Free-text 'why' is "
            "never char-truncated."
        ),
    )

    _inputs: List[InputPort] = []
    _outputs: List[OutputPort] = []
    _field_schema: ClassVar[Dict[str, FieldSchema]] = {}
    _img_url: ClassVar[Optional[str]] = None
    _product_scope: ClassVar[ProductScope] = ProductScope.ALL
    _broker_provider: ClassVar[BrokerProvider] = BrokerProvider.ALL
    _connection_rules: ClassVar[List["ConnectionRule"]] = []
    _rate_limit: ClassVar[Optional["RateLimitConfig"]] = None
    _risk_features: ClassVar[Set[str]] = set()

    _version: ClassVar[str] = "1.0.0"
    _updated_at: ClassVar[str] = "2026-05-19"
    _change_note: ClassVar[Optional[str]] = None

    model_config = ConfigDict(use_enum_values=True, extra="allow")

    def get_inputs(self) -> List[InputPort]:
        return self._inputs

    def get_outputs(self) -> List[OutputPort]:
        return self._outputs

    def validate_config(self) -> bool:
        return True

    @classmethod
    def get_field_schema(cls) -> Dict[str, "FieldSchema"]:
        return {}

    @classmethod
    def is_tool_enabled(cls) -> bool:
        return False

    @classmethod
    def _to_snake_case(cls, name: str) -> str:
        import re
        name = name.replace("Node", "")
        s1 = re.sub(r'(.)([A-Z][a-z]+)', r'\1_\2', name)
        return re.sub(r'([a-z0-9])([A-Z])', r'\1_\2', s1).lower()

    @classmethod
    def as_tool_schema(cls, locale: str = "en") -> Dict[str, Any]:
        field_schemas = cls.get_field_schema()
        parameters = {}
        for field_name, fs in field_schemas.items():
            param = {
                "type": fs.type.value if hasattr(fs.type, 'value') else str(fs.type),
                "required": fs.required,
            }
            if fs.description:
                param["description"] = fs.description
            if fs.enum_values:
                param["enum"] = fs.enum_values
            if fs.default is not None:
                param["default"] = fs.default
            if hasattr(fs, 'object_schema') and fs.object_schema:
                param["object_schema"] = fs.object_schema
            if hasattr(fs, 'example') and fs.example is not None:
                param["example"] = fs.example
            if hasattr(fs, 'expected_type') and fs.expected_type:
                param["expected_type"] = fs.expected_type
            parameters[field_name] = param

        returns = {}
        try:
            temp_instance = cls(id="__tool_schema__", type=cls.__name__)
            instance_outputs = temp_instance.get_outputs()
        except Exception:
            instance_outputs = []
        for out in instance_outputs:
            out_dict = {"type": out.type}
            if out.description:
                out_dict["description"] = out.description
            returns[out.name] = out_dict

        result = {
            "tool_name": cls._to_snake_case(cls.__name__),
            "node_type": cls.__name__,
            "display_name": f"i18n:nodes.{cls.__name__}.name",
            "description": cls.__doc__.strip() if cls.__doc__ else "",
            "parameters": parameters,
            "returns": returns,
        }

        from programgarden_core.i18n.translator import _translate_i18n_strings
        return _translate_i18n_strings(result, locale)


class PluginNode(BaseNode):
    """
    플러그인을 사용하는 노드의 베이스 클래스

    ConditionNode, NewOrderNode, ModifyOrderNode, CancelOrderNode 등이 상속
    """

    plugin: str = Field(..., description="플러그인 ID (예: RSI, MarketOrder)")
    plugin_version: Optional[str] = Field(
        default=None, description="플러그인 버전 (예: 1.2.0)"
    )
    fields: Dict[str, Any] = Field(
        default_factory=dict,
        description="플러그인 필드 (고정값, 바인딩, 표현식 지원)",
    )

    def get_plugin_ref(self) -> str:
        if self.plugin_version:
            return f"{self.plugin}@{self.plugin_version}"
        return self.plugin

    def has_expressions(self) -> bool:
        from programgarden_core.models.field_binding import is_expression
        return any(is_expression(v) for v in self.fields.values())


class BaseMessagingNode(BaseNode):
    """
    메시징 노드의 베이스 클래스 (커뮤니티 확장용)

    TelegramNode, SlackNode, DiscordNode 등이 상속.
    각 노드는 execute() 메서드를 구현해야 함.

    Credential 자동 주입:
        credential_id를 설정하면 GenericNodeExecutor가 실행 전에
        credential 값을 노드 필드에 자동 주입합니다.

        Example:
            class TelegramNode(BaseMessagingNode):
                bot_token: Optional[str] = None  # credential에서 자동 주입됨
                chat_id: Optional[str] = None

                async def execute(self, context):
                    # self.bot_token에 이미 값이 있음!
                    url = f"https://api.telegram.org/bot{self.bot_token}/sendMessage"

    Resilience (Retry/Fallback):
        외부 API 호출 실패 시 자동 재시도 및 실패 처리 설정.

        Example:
            class MyAPINode(BaseMessagingNode):
                resilience: ResilienceConfig = Field(
                    default_factory=lambda: ResilienceConfig(
                        retry=RetryConfig(enabled=True, max_retries=3),
                        fallback=FallbackConfig(mode=FallbackMode.SKIP),
                    )
                )
    """

    category: NodeCategory = NodeCategory.MESSAGING

    template: Optional[str] = Field(
        default=None,
        description="Message template with {{ }} placeholders (e.g., '체결: {{symbol}} {{quantity}}주 @ {{price}}')",
    )

    credential_id: Optional[str] = Field(
        default=None,
        description="Credential ID from CredentialRegistry. 해당 credential의 필드들이 노드 필드에 자동 주입됨",
    )

    resilience: ResilienceConfig = Field(
        default_factory=ResilienceConfig,
        description="외부 API 호출 실패 시 재시도 및 실패 처리 설정",
    )
    
    _inputs: List[InputPort] = [
        InputPort(
            name="event",
            type="event_data",
            description="Event data to send notification",
            required=False,
        ),
        InputPort(
            name="trigger",
            type="signal",
            description="Manual trigger signal",
            required=False,
        ),
    ]
    
    _outputs: List[OutputPort] = [
        OutputPort(
            name="sent",
            type="signal",
            description="Notification sent confirmation",
        ),
    ]
    
    async def execute(self, context: Any) -> Dict[str, Any]:
        raise NotImplementedError("Subclass must implement execute()")

    def is_retryable_error(self, error: Exception) -> Optional[RetryableError]:
        error_str = str(error).lower()

        if "timeout" in error_str or "timed out" in error_str:
            return RetryableError.TIMEOUT
        if "429" in error_str or "rate limit" in error_str or "too many requests" in error_str:
            return RetryableError.RATE_LIMIT
        if "connection" in error_str or "network" in error_str or "unreachable" in error_str:
            return RetryableError.NETWORK_ERROR
        if any(code in error_str for code in ["500", "502", "503", "504"]):
            return RetryableError.SERVER_ERROR

        return None

    @classmethod
    def get_resilience_field_schema(cls) -> Dict[str, FieldSchema]:
        return {
            "resilience.retry.enabled": FieldSchema(
                name="resilience.retry.enabled",
                type=FieldType.BOOLEAN,
                label="재시도 활성화",
                description="실패 시 자동으로 재시도합니다",
                default=False,
                category=FieldCategory.SETTINGS,
            ),
            "resilience.retry.max_retries": FieldSchema(
                name="resilience.retry.max_retries",
                type=FieldType.INTEGER,
                label="최대 재시도 횟수",
                description="1~10회 사이로 설정",
                default=3,
                min=1,
                max=10,
                category=FieldCategory.SETTINGS,
                depends_on={"resilience.retry.enabled": True},
            ),
            "resilience.retry.base_delay": FieldSchema(
                name="resilience.retry.base_delay",
                type=FieldType.NUMBER,
                label="재시도 대기 시간 (초)",
                description="첫 재시도까지 대기 시간",
                default=1.0,
                min=0.1,
                max=30.0,
                category=FieldCategory.SETTINGS,
                depends_on={"resilience.retry.enabled": True},
            ),
            "resilience.fallback.mode": FieldSchema(
                name="resilience.fallback.mode",
                type=FieldType.STRING,
                label="실패 시 동작",
                description="모든 재시도 실패 후 동작",
                default="error",
                options=[
                    {"value": "error", "label": "워크플로우 중단"},
                    {"value": "skip", "label": "이 노드 건너뛰기"},
                    {"value": "default_value", "label": "기본값 사용"},
                ],
                category=FieldCategory.SETTINGS,
            ),
            "resilience.fallback.default_value": FieldSchema(
                name="resilience.fallback.default_value",
                type=FieldType.JSON,
                label="기본값",
                description="실패 시 반환할 기본값 (JSON)",
                category=FieldCategory.SETTINGS,
                depends_on={"resilience.fallback.mode": "default_value"},
            ),
        }
