import logging
import os
from dotenv import load_dotenv
import asyncio
from programgarden_finance import LS, CIDBT01000
import logging
logger = logging.getLogger(__name__)
from datetime import datetime

load_dotenv()


async def test_req_CIDBT01000():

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

    req = ls.overseas_futureoption().order().CIDBT01000(
        body=CIDBT01000.CIDBT01000InBlock1(
            OrdDt=ord_dt,
            OvrsFutsOrgOrdNo="2278",
            IsuCodeVal="ADZ25",
            FutsOrdTpCode="3",
        )
    )
    print(await req.req_async())

if __name__ == "__main__":
    if os.environ.get("ALLOW_EXAMPLE_ORDERS") != "1":
        raise SystemExit("Order example blocked. Review account and order parameters before explicitly opting in.")
    asyncio.run(test_req_CIDBT01000())
