import asyncio
from dataclasses import dataclass, field
from datetime import datetime
import hashlib
import logging
import re
import time

from programgarden.database.broker_evidence import StartupEvidenceUnavailable, broker_message, checked_body

logger = logging.getLogger(__name__)

_RESPONSE_CODE_REASON = "CIDBQ02400: unverified_response_code="


def broker_business_day(value):
    if not isinstance(value, str) or not re.fullmatch(r"[0-9]{8}", value):
        return ""
    try:
        datetime.strptime(value, "%Y%m%d")
    except ValueError:
        return ""
    return value


def blank_date_unverified(response):
    return (f"CIDBQ02400: blank_date_unverified rsp_cd={getattr(response, 'rsp_cd', None)} "
            f"rsp_msg={broker_message(getattr(response, 'rsp_msg', None))}")


def is_paper_client(ls):
    return getattr(getattr(ls, "token_manager", None), "paper_trading", None) is True


@dataclass(frozen=True)
class PaperFuturesScope:
    manager: object = field(repr=False)
    key_digest: str = field(repr=False)
    started: float

    @classmethod
    def capture(cls, ls):
        manager = getattr(ls, "token_manager", None)
        key = getattr(manager, "appkey", None)
        if not is_paper_client(ls) or not isinstance(key, str) or not key:
            raise StartupEvidenceUnavailable("paper_futures_business_date: unavailable_client_scope")
        return cls(manager, hashlib.sha256(key.encode()).hexdigest(), time.monotonic())

    def check(self, ls):
        current = self.capture(ls)
        if current.manager is not self.manager or current.key_digest != self.key_digest:
            raise StartupEvidenceUnavailable("paper_futures_business_date: client_scope_changed")
        age = time.monotonic() - self.started
        if age < 0 or age > 60:
            raise StartupEvidenceUnavailable("paper_futures_business_date: expired_observation")


@dataclass(frozen=True)
class PaperFuturesBusinessDate:
    day: str
    account: str = field(repr=False)
    scope: PaperFuturesScope = field(repr=False)

    @property
    def blank_date(self):
        return not self.day

    async def check_orders(self, ls, response, query):
        self.scope.check(ls)
        try:
            body = await checked_body(response, "CIDBQ02400", query, paper_trading=True)
        except StartupEvidenceUnavailable as exc:
            if self.blank_date and str(exc).startswith(_RESPONSE_CODE_REASON):
                raise StartupEvidenceUnavailable(blank_date_unverified(response)) from None
            raise
        echo = body["CIDBQ02400OutBlock1"]
        request = next(iter(query.request_data.body.values()))
        expected = request.model_dump(exclude={"RecCnt"})
        if (request.ThdayTpCode != "1" or request.QrySrtDt != self.day
                or request.QryEndDt != self.day or not isinstance(echo, dict)
                or (self.account and echo.get("AcntNo") != self.account)
                or any(name not in echo or echo[name] != value for name, value in expected.items())):
            raise StartupEvidenceUnavailable("CIDBQ02400: business_date_scope_mismatch")
        self.scope.check(ls)
        return response.block2


async def from_current_positions(ls, response, query, scope):
    scope.check(ls)
    body = await checked_body(response, "CIDBQ01500", query, paper_trading=True)
    echo = body["CIDBQ01500OutBlock1"]
    request = next(iter(query.request_data.body.values()))
    expected = {"AcntTpCode": "1", "QryDt": "", "BalTpCode": "2", "FcmAcntNo": ""}
    if any(getattr(request, name) != value for name, value in expected.items()):
        raise StartupEvidenceUnavailable("CIDBQ01500: current_date_query_required")
    if not isinstance(echo, dict) or any(echo.get(name) != value for name, value in expected.items() if name != "QryDt"):
        raise StartupEvidenceUnavailable("CIDBQ01500: business_date_scope_mismatch")
    day, account = broker_business_day(echo.get("QryDt")), echo.get("AcntNo")
    if not isinstance(account, str) or not account.strip():
        if day:
            raise StartupEvidenceUnavailable("CIDBQ01500: unavailable_account_echo")
        account = ""
    if not day:
        logger.info("CIDBQ01500: paper server returned no business date; "
                    "using the published blank-date CIDBQ02400 same-day form")
    scope.check(ls)
    return PaperFuturesBusinessDate(day, account, scope)


async def read_current_business_date(ls):
    from programgarden_finance import CIDBQ01500

    scope = PaperFuturesScope.capture(ls)
    query = ls.overseas_futureoption().accno().CIDBQ01500(body=CIDBQ01500.CIDBQ01500InBlock1(
        RecCnt=1, AcntTpCode="1", FcmAcntNo="", QryDt="", BalTpCode="2"))
    response = await query.req_async()
    return await from_current_positions(ls, response, query, scope)


BUSINESS_DAY_UNAVAILABLE = "broker_business_day_unavailable"
BUSINESS_DAY_AVAILABLE = "broker_business_day_available"
INFORMATIONAL_BROKER_EVENT_TYPES = frozenset({BUSINESS_DAY_UNAVAILABLE, BUSINESS_DAY_AVAILABLE})
MARKET_OPEN_WAIT_NOTICE = "market_open_wait"
RECHECK_AFTER_SEC = 300
REPEAT_AFTER_SEC = 60
RECHECK_TIMEOUT_SEC = 30


class BusinessDayNotice:

    def __init__(self):
        self.active = False
        self.broker_node_id = None
        self._ls = None
        self._last_read = None
        self._last_applied_read = None
        self._last_sent = None
        self._in_flight = False
        self._background = None

    def due(self, now=None):
        now = time.monotonic() if now is None else now
        return (self.active and not self._in_flight and self._ls is not None
                and (self._last_read is None or now - self._last_read >= RECHECK_AFTER_SEC))

    def _repeat_due(self, now):
        return self._last_sent is not None and now - self._last_sent >= REPEAT_AFTER_SEC

    def needs_refresh(self, now=None):
        now = time.monotonic() if now is None else now
        return self.active and not self._in_flight and (self.due(now) or self._repeat_due(now))

    async def observe(self, context, paper_day, *, source, ls, broker_node_id=None):
        if paper_day is None:
            return
        started = paper_day.scope.started
        if self._last_applied_read is not None and started < self._last_applied_read:
            return
        self._last_applied_read = started
        self._last_read = started if self._last_read is None else max(self._last_read, started)
        if broker_node_id and not self.broker_node_id:
            self.broker_node_id = broker_node_id
        if paper_day.day:
            if self.active:
                self.active, self._ls = False, None
                logger.info("CIDBQ01500: paper server returned a business date again; waiting notice cleared")
                await self._send(context, active=False, source=source)
            return
        self._ls = ls
        if not self.active:
            self.active = True
            await self._send(context, active=True, source=source)
        elif self._last_sent is None or self._repeat_due(time.monotonic()):
            await self._send(context, active=True, source=source)

    async def refresh(self, context, source):
        if not self.active or self._in_flight:
            return
        now = time.monotonic()
        if self.due(now):
            await self.recheck(context, source)
        elif self._repeat_due(now):
            await self._send(context, active=True, source=source)

    async def recheck(self, context, source):
        ls = self._ls
        if not self.active or self._in_flight or ls is None or not is_paper_client(ls):
            return
        if not getattr(context, "is_running", True) or getattr(context, "is_shutdown", False):
            return
        self._in_flight = True
        self._last_read = time.monotonic()
        try:
            paper_day = await asyncio.wait_for(read_current_business_date(ls), timeout=RECHECK_TIMEOUT_SEC)
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            logger.info("CIDBQ01500 business-date re-check unavailable (%s); waiting notice kept",
                        type(exc).__name__)
            return
        finally:
            self._in_flight = False
        await self.observe(context, paper_day, source=source, ls=ls)

    async def _send(self, context, *, active, source):
        from programgarden_core.bases.listener import RiskEvent

        self._last_sent = time.monotonic()
        notify = getattr(context, "notify_risk_event", None)
        if notify is None:
            return
        try:
            await notify(RiskEvent(
                job_id=getattr(context, "job_id", None),
                event_type=BUSINESS_DAY_UNAVAILABLE if active else BUSINESS_DAY_AVAILABLE,
                severity="info",
                action_hint="advisory",
                details={
                    "notice": MARKET_OPEN_WAIT_NOTICE,
                    "active": active,
                    "broker_node_id": self.broker_node_id,
                    "product": "overseas_futures",
                    "trading_mode": "paper",
                    "source": source,
                    "evidence": "CIDBQ01500.QryDt",
                    "recheck_after_sec": RECHECK_AFTER_SEC,
                    "is_error": False,
                    "is_trade": False,
                },
            ))
        except Exception as exc:
            logger.warning("Waiting notice delivery failed: %s", type(exc).__name__)


def business_day_notice(context):
    if (not hasattr(context, '_business_day_notice')):
        return None
    notice = context._business_day_notice
    if notice is None:
        notice = context._business_day_notice = BusinessDayNotice()
    return notice


async def observe_business_day(context, paper_day, *, source, ls, broker_node_id=None):
    notice = business_day_notice(context)
    if notice is None or paper_day is None or not is_paper_client(ls):
        return
    try:
        await notice.observe(context, paper_day, source=source, ls=ls, broker_node_id=broker_node_id)
    except Exception as exc:
        logger.warning("Waiting notice update failed: %s", type(exc).__name__)


def refresh_business_day_notice_in_background(context, source, start_task):
    notice = business_day_notice(context)
    if notice is None or not notice.needs_refresh():
        return None
    if notice._background is not None and not notice._background.done():
        return None
    notice._background = start_task(refresh_business_day_notice(context, source))
    return notice._background


async def refresh_business_day_notice(context, source):
    notice = business_day_notice(context)
    if notice is None or not notice.active:
        return
    try:
        await notice.refresh(context, source)
    except asyncio.CancelledError:
        raise
    except Exception as exc:
        logger.warning("Waiting notice re-check failed: %s", type(exc).__name__)
