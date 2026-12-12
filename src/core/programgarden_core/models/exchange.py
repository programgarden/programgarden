
from typing import Dict, List, Literal, Optional
from pydantic import BaseModel, Field
from enum import Enum


class ProductType(str, Enum):
    OVERSEAS_STOCK = "overseas_stock"
    OVERSEAS_FUTURES = "overseas_futures"
    KOREA_STOCK = "korea_stock"


class ExchangeInfo(BaseModel):
    code: str = Field(..., description="API용 거래소 코드 (예: 81, 82, CME)")
    name: str = Field(..., description="사용자 친화적 이름 (예: NYSE, NASDAQ)")
    full_name: str = Field(default="", description="거래소 전체 이름")
    country: str = Field(default="US", description="국가 코드")
    currency: str = Field(default="USD", description="기본 통화")
    
    
class ExchangeRegistry:
    
    def __init__(self):
        self._exchanges: Dict[str, Dict[str, ExchangeInfo]] = {}
        self._name_to_code: Dict[str, Dict[str, str]] = {}
        self._code_to_name: Dict[str, Dict[str, str]] = {}
        
        self._load_ls_exchanges()
    
    def _load_ls_exchanges(self):
        
        ls_overseas_stock = {
            "NYSE": ExchangeInfo(
                code="81",
                name="NYSE",
                full_name="New York Stock Exchange",
                country="US",
                currency="USD"
            ),
            "AMEX": ExchangeInfo(
                code="81",
                name="AMEX",
                full_name="American Stock Exchange",
                country="US",
                currency="USD"
            ),
            "NASDAQ": ExchangeInfo(
                code="82",
                name="NASDAQ",
                full_name="NASDAQ Stock Market",
                country="US",
                currency="USD"
            ),
        }
        
        ls_overseas_futures = {
            "CME": ExchangeInfo(
                code="CME",
                name="CME",
                full_name="Chicago Mercantile Exchange",
                country="US",
                currency="USD"
            ),
            "COMEX": ExchangeInfo(
                code="COMEX",
                name="COMEX",
                full_name="Commodity Exchange",
                country="US",
                currency="USD"
            ),
            "NYMEX": ExchangeInfo(
                code="NYMEX",
                name="NYMEX",
                full_name="New York Mercantile Exchange",
                country="US",
                currency="USD"
            ),
            "CBOT": ExchangeInfo(
                code="CBOT",
                name="CBOT",
                full_name="Chicago Board of Trade",
                country="US",
                currency="USD"
            ),
            "SGX": ExchangeInfo(
                code="SGX",
                name="SGX",
                full_name="Singapore Exchange",
                country="SG",
                currency="USD"
            ),
            "EUREX": ExchangeInfo(
                code="EUREX",
                name="EUREX",
                full_name="Eurex Exchange",
                country="DE",
                currency="EUR"
            ),
            "HKEX": ExchangeInfo(
                code="HKEX",
                name="HKEX",
                full_name="Hong Kong Exchanges",
                country="HK",
                currency="HKD"
            ),
            "OSE": ExchangeInfo(
                code="OSE",
                name="OSE",
                full_name="Osaka Exchange",
                country="JP",
                currency="JPY"
            ),
            "ICE": ExchangeInfo(
                code="ICE",
                name="ICE",
                full_name="Intercontinental Exchange",
                country="US",
                currency="USD"
            ),
        }
        
        ls_korea_stock = {
            "KRX": ExchangeInfo(
                code="KRX",
                name="KRX",
                full_name="Korea Exchange",
                country="KR",
                currency="KRW",
            ),
        }

        self.register_exchanges("ls", ProductType.OVERSEAS_STOCK, ls_overseas_stock)
        self.register_exchanges("ls", ProductType.OVERSEAS_FUTURES, ls_overseas_futures)
        self.register_exchanges("ls", ProductType.KOREA_STOCK, ls_korea_stock)
    
    def register_exchanges(
        self, 
        broker: str, 
        product: ProductType, 
        exchanges: Dict[str, ExchangeInfo]
    ):
        key = f"{broker}:{product.value}"
        self._exchanges[key] = exchanges
        
        self._name_to_code[key] = {name: info.code for name, info in exchanges.items()}
        self._code_to_name[key] = {info.code: name for name, info in exchanges.items()}
    
    def get_exchanges(
        self, 
        broker: str, 
        product: ProductType
    ) -> Dict[str, ExchangeInfo]:
        key = f"{broker}:{product.value}"
        return self._exchanges.get(key, {})
    
    def get_exchange_list(
        self, 
        broker: str, 
        product: ProductType
    ) -> List[str]:
        return list(self.get_exchanges(broker, product).keys())
    
    def name_to_code(
        self, 
        broker: str, 
        product: ProductType, 
        name: str
    ) -> Optional[str]:
        key = f"{broker}:{product.value}"
        mapping = self._name_to_code.get(key, {})
        return mapping.get(name.upper())
    
    def code_to_name(
        self, 
        broker: str, 
        product: ProductType, 
        code: str
    ) -> Optional[str]:
        key = f"{broker}:{product.value}"
        mapping = self._code_to_name.get(key, {})
        return mapping.get(code)
    
    def get_default_exchange(
        self, 
        broker: str, 
        product: ProductType
    ) -> Optional[str]:
        exchanges = self.get_exchange_list(broker, product)
        if not exchanges:
            return None
        
        if product == ProductType.OVERSEAS_STOCK:
            return "NASDAQ" if "NASDAQ" in exchanges else exchanges[0]
        
        if product == ProductType.OVERSEAS_FUTURES:
            return "CME" if "CME" in exchanges else exchanges[0]

        if product == ProductType.KOREA_STOCK:
            return "KRX" if "KRX" in exchanges else exchanges[0]

        return exchanges[0]


exchange_registry = ExchangeRegistry()


class SymbolEntry(BaseModel):
    exchange: str = Field(..., description="거래소 이름 (NYSE, NASDAQ, CME 등)")
    symbol: str = Field(..., description="종목코드 (AAPL, NVDA, NQH25 등)")
    
    def to_api_symbol(self, broker: str, product: ProductType) -> str:
        if product == ProductType.KOREA_STOCK:
            return self.symbol

        code = exchange_registry.name_to_code(broker, product, self.exchange)
        if code is None:
            raise ValueError(f"Unknown exchange: {self.exchange}")
        
        if product == ProductType.OVERSEAS_STOCK:
            return f"{code}{self.symbol}"
        
        return self.symbol
    
    def get_exchange_code(self, broker: str, product: ProductType) -> str:
        code = exchange_registry.name_to_code(broker, product, self.exchange)
        if code is None:
            raise ValueError(f"Unknown exchange: {self.exchange}")
        return code
    
    def to_dict(self) -> dict:
        return {"exchange": self.exchange, "symbol": self.symbol}
    
    @classmethod
    def from_any(cls, value: any) -> "SymbolEntry":
        if isinstance(value, SymbolEntry):
            return value
        
        if isinstance(value, dict):
            exchange = value.get("exchange")
            symbol = value.get("symbol")
            
            if not symbol:
                raise ValueError(f"Symbol is required: {value}")
            
            if not exchange:
                exchange = _guess_exchange(symbol)
            
            return cls(exchange=exchange, symbol=symbol)
        
        if isinstance(value, str):
            exchange = _guess_exchange(value)
            return cls(exchange=exchange, symbol=value)
        
        raise ValueError(f"Cannot convert to SymbolEntry: {type(value).__name__} = {value}")


def _guess_exchange(symbol: str) -> str:
    import re
    if re.match(r"^[A-Z]{2,4}[FGHJKMNQUVXZ]\d{2}$", symbol.upper()):
        prefix = symbol[:2].upper()
        if prefix in ("NQ", "ES", "MNQ", "MES", "RTY"):
            return "CME"
        elif prefix in ("GC", "SI", "HG"):
            return "COMEX"
        elif prefix in ("CL", "NG"):
            return "NYMEX"
        return "CME"
    
    return "NASDAQ"


def normalize_symbol(value: any) -> SymbolEntry:
    return SymbolEntry.from_any(value)


def normalize_symbols(values: list) -> list:
    if not values:
        return []
    
    result = []
    for v in values:
        try:
            entry = normalize_symbol(v)
            result.append(entry)
        except ValueError as e:
            import logging
            logging.warning(f"Failed to normalize symbol: {v} - {e}")
    
    return result


def symbols_to_dict_list(symbols: list) -> list:
    result = []
    for s in symbols:
        if isinstance(s, SymbolEntry):
            result.append(s.to_dict())
        elif isinstance(s, dict):
            if "exchange" in s and "symbol" in s:
                result.append({"exchange": s["exchange"], "symbol": s["symbol"]})
            elif "symbol" in s:
                sym = s["symbol"]
                exchange = _guess_exchange(sym)
                result.append({"exchange": exchange, "symbol": sym})
        elif isinstance(s, str):
            exchange = _guess_exchange(s)
            result.append({"exchange": exchange, "symbol": s})
    
    return result


def extract_symbol_codes(symbols: list) -> list:
    result = []
    for s in symbols:
        if isinstance(s, SymbolEntry):
            result.append(s.symbol)
        elif isinstance(s, dict):
            result.append(s.get("symbol", str(s)))
        elif isinstance(s, str):
            result.append(s)
    return result
