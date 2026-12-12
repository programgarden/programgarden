
from dataclasses import dataclass


@dataclass
class URLS:
    LS_URL = 'https://openapi.ls-sec.co.kr:8080'

    OAUTH_URL = f"{LS_URL}/oauth2/token"
    ACCNO_URL = f"{LS_URL}/overseas-stock/accno"
    CHART_URL = f"{LS_URL}/overseas-stock/chart"
    MARKET_URL = f"{LS_URL}/overseas-stock/market-data"
    ORDER_URL = f"{LS_URL}/overseas-stock/order"

    KOREA_STOCK_MARKET_URL = f"{LS_URL}/stock/market-data"
    KOREA_STOCK_CHART_URL = f"{LS_URL}/stock/chart"
    KOREA_STOCK_HIGH_ITEM_URL = f"{LS_URL}/stock/high-item"
    KOREA_STOCK_ETC_URL = f"{LS_URL}/stock/etc"
    KOREA_STOCK_ACCNO_URL = f"{LS_URL}/stock/accno"
    KOREA_STOCK_ORDER_URL = f"{LS_URL}/stock/order"
    KOREA_STOCK_ETF_URL = f"{LS_URL}/stock/etf"
    KOREA_STOCK_FRGR_ITT_URL = f"{LS_URL}/stock/frgr-itt"
    KOREA_STOCK_SECTOR_URL = f"{LS_URL}/stock/sector"
    KOREA_STOCK_INDTP_URL = f"{LS_URL}/indtp/market-data"
    KOREA_STOCK_INDTP_CHART_URL = f"{LS_URL}/indtp/chart"
    KOREA_STOCK_INVESTOR_URL = f"{LS_URL}/stock/investor"
    KOREA_STOCK_PROGRAM_URL = f"{LS_URL}/stock/program"

    FO_MARKET_URL = f"{LS_URL}/overseas-futureoption/market-data"
    FO_ACCNO_URL = f"{LS_URL}/overseas-futureoption/accno"
    FO_CHART_URL = f"{LS_URL}/overseas-futureoption/chart"
    FO_ORDER_URL = f"{LS_URL}/overseas-futureoption/order"

    WSS_URL = "wss://openapi.ls-sec.co.kr:9443/websocket"
    WSS_URL_FAKE = "wss://openapi.ls-sec.co.kr:29443/websocket"

    @classmethod
    def get_wss_url(cls, paper_trading: bool = False) -> str:
        return cls.WSS_URL_FAKE if paper_trading else cls.WSS_URL
