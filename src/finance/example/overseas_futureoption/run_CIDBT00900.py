import logging
import os
from dotenv import load_dotenv
import asyncio
from programgarden_finance import LS, CIDBT00900
import logging
logger = logging.getLogger(__name__)
from datetime import datetime

load_dotenv()


async def test_req_CIDBT00900():

    logging.basicConfig(level=logging.DEBUG)

    ls = LS()

    login_result = ls.login(
        appkey=os.getenv("APPKEY_FUTURE_FAKE"),
        appsecretkey=os.getenv("APPSECRET_FUTURE_FAKE"),
        paper_trading=True,
    )

    if login_result is False:
        logger.error("로그인 실패")
        return

    ord_dt = datetime.now().strftime("%Y%m%d")

    req = ls.overseas_futureoption().order().CIDBT00900(
        body=CIDBT00900.CIDBT00900InBlock1(
            OrdDt=ord_dt,
            OvrsFutsOrgOrdNo="2250",
            IsuCodeVal="ADZ25",
            FutsOrdTpCode="2",
            BnsTpCode="2",
            FutsOrdPtnCode="2",
            OvrsDrvtOrdPrc=0.64935,
            CndiOrdPrc=0,
            OrdQty=1,
        )
    )
    print(await req.req_async())

if __name__ == "__main__":
    if os.environ.get("ALLOW_EXAMPLE_ORDERS") != "1":
        raise SystemExit("Order example blocked. Review account and order parameters before explicitly opting in.")
    asyncio.run(test_req_CIDBT00900())
