
from abc import ABC
import asyncio
import json
from typing import Callable, Dict, List, Optional, Any, Tuple, TypeVar
import importlib
import random
import ssl
import time

from websockets import ClientConnection, connect
import inspect
from websockets.exceptions import WebSocketException
from programgarden_finance.ls.config import URLS
from programgarden_finance.ls.token_manager import TokenManager
from programgarden_finance.ls.token_errors import TOKEN_RSP_CODES

T = TypeVar("T")

_RESPONSE_CLASS_CACHE: Dict[str, Optional[tuple]] = {}

_RESPONSE_MODULE_BASES = [
    "programgarden_finance.ls.overseas_stock.real",
    "programgarden_finance.ls.overseas_futureoption.real",
    "programgarden_finance.ls.korea_stock.real",
    "programgarden_finance.ls.common.real",
]

DEFAULT_MAX_SUBSCRIBE_SYMBOLS = 100


class SubscriptionLimitExceeded(RuntimeError):
    """"""


class RealRequestAbstract(ABC):

    _STABLE_CONNECTION_SEC = 30.0
    _UNSTABLE_BACKOFF_CAP_MULTIPLIER = 2.0

    def __init__(
        self,
        reconnect=True,
        recv_timeout=5.0,
        ping_interval=30.0,
        ping_timeout=5.0,
        max_backoff=60.0,
        token_manager: Optional[TokenManager] = None,
        max_subscribe_symbols: int = DEFAULT_MAX_SUBSCRIBE_SYMBOLS,
        reregister_account_events_on_reconnect: bool = True,
    ):
        super().__init__()

        self._reconnect = reconnect
        self._recv_timeout = recv_timeout
        self._ping_interval = ping_interval
        self._ping_timeout = ping_timeout
        self._max_backoff = max_backoff
        self._token_manager = token_manager
        self._max_subscribe_symbols = max_subscribe_symbols
        self._reregister_account_events_on_reconnect = bool(reregister_account_events_on_reconnect)

        self._connected_event = asyncio.Event()

        self._ws: Optional[ClientConnection] = None
        self._listen_task = None
        self._as01234_connect = False
        self._sc01234_connect = False
        self._on_message_listeners: Dict[str, List[Callable[[Any], Any]]] = {}
        self._ref_count = 0
        self._ref_lock = asyncio.Lock()
        self._subscribed_symbols: Dict[str, List[str]] = {}
        self._stop = False
        self._last_message_time: float = 0.0
        self._ssl_context: Optional[ssl.SSLContext] = None
        self._send_tasks: set = set()
        self._reconnect_pending = False

    async def is_connected(self) -> bool:
        return self._connected_event.is_set()

    def get_subscribed_symbols(self) -> Dict[str, List[str]]:
        return dict(self._subscribed_symbols)

    def get_subscription_count(self) -> int:
        return sum(len(syms) for syms in self._subscribed_symbols.values())

    def get_subscription_capacity(self) -> Optional[int]:
        if self._max_subscribe_symbols <= 0:
            return None
        return max(0, self._max_subscribe_symbols - self.get_subscription_count())

    def get_staleness_sec(self) -> float:
        import time
        if self._last_message_time <= 0:
            return 0.0
        return time.time() - self._last_message_time

    async def _sleep(self, delay: float) -> None:
        await asyncio.sleep(delay)

    def _log_text(self, value: Any, limit: int = 200) -> str:
        text = "" if value is None else " ".join(str(value).split())
        token = getattr(self._token_manager, "access_token", None)
        if token and isinstance(token, str):
            text = text.replace(token, "***")
        if len(text) > limit:
            text = text[:limit] + "…"
        return text

    async def _refresh_token_before_connect(self, force: bool = False) -> None:
        tm = self._token_manager
        if tm is None:
            return
        import logging
        _logger = logging.getLogger("programgarden_finance.real")
        try:
            if not force and not tm.is_expired():
                return
            refresh = getattr(tm, "ensure_fresh_token_async", None)
            if refresh is None:
                return
            ok = await refresh(force_refresh=True) if force else await refresh()
            _logger.log(
                logging.INFO if ok else (logging.WARNING if force else logging.DEBUG),
                "WebSocket 접속 전 토큰 갱신 %s (force=%s)", "완료" if ok else "실패", force,
            )
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            _logger.warning(
                "WebSocket 접속 전 토큰 갱신 실패 (force=%s): %s", force, type(exc).__name__
            )

    def _send_frame(self, payload: Dict[str, Any]) -> "asyncio.Task":
        header = payload.get("header") or {}
        body = payload.get("body") or {}
        label = (
            f"tr_cd={body.get('tr_cd', '')} tr_type={header.get('tr_type', '')} "
            f"tr_key={str(body.get('tr_key') or '').strip()}"
        )
        task = asyncio.create_task(self._ws.send(json.dumps(payload)))
        self._send_tasks.add(task)

        def _on_done(t: "asyncio.Task") -> None:
            self._send_tasks.discard(t)
            if t.cancelled():
                return
            exc = t.exception()
            if exc is None:
                return
            import logging
            logging.getLogger("programgarden_finance.real").log(
                logging.DEBUG if self._reconnect_pending else logging.WARNING,
                f"WebSocket 전송 실패 ({label}): {type(exc).__name__}",
            )

        task.add_done_callback(_on_done)
        return task

    async def connect(
        self,
        wait: bool = True,
        timeout: float = 5.0,
    ):

        need_connect = False
        async with self._ref_lock:
            self._ref_count += 1

            if self._connected_event.is_set():
                return

            if self._listen_task is not None and not self._listen_task.done():
                need_connect = False
            else:
                self._stop = False
                need_connect = True

        if not need_connect:
            if wait:
                try:
                    await asyncio.wait_for(self._connected_event.wait(), timeout=timeout)
                except asyncio.TimeoutError:
                    raise RuntimeError("Timeout waiting for websocket connection")
            return

        async def _connection_loop():
            backoff = 1.0
            connected_once = False
            drop_streak = 0
            token_rejected = False
            forced_reissue_used = False
            while not self._stop:
                _force_token = token_rejected and not forced_reissue_used
                await self._refresh_token_before_connect(force=_force_token)
                if _force_token:
                    forced_reissue_used = True
                token_rejected = False
                opened_at = None
                closed_at = None
                close_code = None
                close_reason = None
                drop_exc = None
                server_closed = False
                received = 0
                last_response = None
                try:
                    target_uri = None
                    if self._token_manager is not None:
                        target_uri = getattr(self._token_manager, "wss_url", None)
                    target_uri = target_uri or URLS.WSS_URL
                    connect_kwargs = {}
                    if str(target_uri).lower().startswith("wss://"):
                        if self._ssl_context is None:
                            self._ssl_context = ssl.create_default_context()
                        connect_kwargs["ssl"] = self._ssl_context
                    async with connect(
                        uri=target_uri,
                        ping_interval=None,
                        ping_timeout=None,
                        **connect_kwargs,
                    ) as ws:
                        self._ws = ws
                        self._reconnect_pending = False
                        opened_at = time.monotonic()
                        try:
                            self._connected_event.set()
                        except Exception:
                            pass

                        is_reconnect = connected_once
                        connected_once = True

                        if is_reconnect and self._subscribed_symbols:
                            import logging
                            _logger = logging.getLogger("programgarden_finance.real")
                            for _tr_cd, _syms in self._subscribed_symbols.items():
                                if _syms:
                                    try:
                                        self._add_message_symbols(list(_syms), _tr_cd)
                                        _logger.info(
                                            f"WebSocket 재연결 후 자동 재구독: "
                                            f"{_tr_cd} {len(_syms)}개 심볼"
                                        )
                                    except Exception as _e:
                                        _logger.error(
                                            f"WebSocket 재구독 실패 ({_tr_cd}): {_e}"
                                        )

                        if is_reconnect and self._reregister_account_events_on_reconnect:
                            self._reregister_account_events()


                        import time as _time
                        self._last_message_time = _time.time()
                        _staleness_warned = False

                        while not self._stop:
                            try:
                                raw = await ws.recv()
                            except asyncio.CancelledError:
                                raise
                            except (WebSocketException, ConnectionError) as exc:
                                closed_at = time.monotonic()
                                drop_exc = exc
                                server_closed = True
                                close_code = getattr(ws, "close_code", None)
                                close_reason = getattr(ws, "close_reason", None)
                                break
                            except Exception:
                                staleness = self.get_staleness_sec()
                                if staleness > 120 and not _staleness_warned:
                                    _staleness_warned = True
                                    import logging
                                    logging.getLogger("programgarden_finance.real").warning(
                                        f"WebSocket 무 데이터 경고: {staleness:.0f}초 동안 "
                                        f"메시지 수신 없음. 연결 상태를 확인하세요."
                                    )
                                continue

                            self._last_message_time = _time.time()
                            _staleness_warned = False
                            received += 1

                            try:
                                resp_json = json.loads(raw)

                            except Exception:
                                continue

                            if not isinstance(resp_json, dict):
                                continue
                            resp_header = resp_json.get('header')
                            if not isinstance(resp_header, dict):
                                continue

                            if resp_header.get('rsp_cd') is not None:
                                last_response = (
                                    resp_header.get('rsp_cd'),
                                    resp_header.get('rsp_msg'),
                                    resp_header.get('tr_cd'),
                                )

                            tr_cd = resp_header.get('tr_cd', None)

                            if not tr_cd or not isinstance(tr_cd, str):
                                continue

                            cached = _RESPONSE_CLASS_CACHE.get(tr_cd)
                            if cached is None:
                                mod = None
                                response_model = response_header_model = response_body_model = None
                                for base in _RESPONSE_MODULE_BASES:
                                    module_name = f"{base}.{tr_cd}.blocks"
                                    try:
                                        m = importlib.import_module(module_name)
                                    except Exception:
                                        continue
                                    try:
                                        response_model = getattr(m, f"{tr_cd}RealResponse")
                                        response_header_model = getattr(m, f"{tr_cd}RealResponseHeader")
                                        response_body_model = getattr(m, f"{tr_cd}RealResponseBody")
                                        mod = m
                                        break
                                    except Exception:
                                        continue

                                if mod is None:
                                    _RESPONSE_CLASS_CACHE[tr_cd] = None
                                    continue

                                _RESPONSE_CLASS_CACHE[tr_cd] = (response_model, response_header_model, response_body_model)
                            else:
                                if cached is None:
                                    continue
                                response_model, response_header_model, response_body_model = cached

                            try:

                                listeners = list(self._on_message_listeners.get(tr_cd) or [])

                                resp_header = resp_json.get('header', {})

                                resp_body = resp_json.get('body', {})
                                resp = response_model(
                                    header=response_header_model.model_validate(resp_header),
                                    body=response_body_model.model_validate(resp_body) if resp_body else None,
                                    rsp_cd=resp_header.get("rsp_cd", ""),
                                    rsp_msg=resp_header.get("rsp_msg", ""),
                                )
                                resp.raw_data = resp_json
                            except Exception as e:
                                resp = response_model(
                                    header=None,
                                    body=None,
                                    rsp_cd="",
                                    rsp_msg="",
                                    error_msg=str(e),
                                )
                                resp.raw_data = resp_json

                            if not listeners:
                                continue

                            loop = asyncio.get_running_loop()
                            for on_message in listeners:
                                self._dispatch_to_listener(loop, on_message, resp)

                except asyncio.CancelledError:
                    break
                except Exception as exc:
                    drop_exc = exc
                    if not self._reconnect:
                        break

                if not self._reconnect or self._stop:
                    break

                self._reconnect_pending = True


                uptime = 0.0
                try:
                    if opened_at is None:
                        backoff_cap = self._max_backoff
                    else:
                        uptime = (closed_at if closed_at is not None else time.monotonic()) - opened_at
                        if uptime >= self._STABLE_CONNECTION_SEC:
                            backoff = 1.0
                            drop_streak = 0
                            forced_reissue_used = False
                        backoff_cap = self._max_backoff * self._UNSTABLE_BACKOFF_CAP_MULTIPLIER
                    delay = float(min(backoff, backoff_cap))
                except Exception:
                    delay = min(max(backoff, 1.0), 60.0)
                drop_streak += 1

                try:
                    token_rejected = (
                        opened_at is not None
                        and uptime < self._STABLE_CONNECTION_SEC
                        and last_response is not None
                        and str(last_response[0] or "").strip() in TOKEN_RSP_CODES
                    )
                except Exception:
                    token_rejected = False

                detail = ""
                try:
                    if opened_at is None:
                        drop_kind = "connect_failed"
                    elif not server_closed:
                        drop_kind = "client_error"
                    elif close_code is None or close_code == 1006:
                        drop_kind = "connection_lost"
                    else:
                        drop_kind = "server_close"
                    if server_closed:
                        code_text = "없음" if close_code is None else str(close_code)
                        reason_text = "'" + self._log_text(close_reason) + "'"
                    else:
                        code_text = reason_text = "없음"
                    if last_response is None:
                        response_text = "없음"
                    else:
                        response_text = f"{self._log_text(last_response[0])} {self._log_text(last_response[1])}"
                        if last_response[2]:
                            response_text += f" (tr_cd={self._log_text(last_response[2])})"
                    detail = (
                        f" | 사유={drop_kind} code={code_text} reason={reason_text}"
                        f" exc={type(drop_exc).__name__ if drop_exc is not None else '없음'}"
                        f" | 유지={uptime:.1f}s | 연속={drop_streak}회 | 수신={received}건"
                        f" | 마지막응답={response_text}"
                    )
                except Exception:
                    detail = ""

                try:
                    import logging
                    _logger = logging.getLogger("programgarden_finance.real")
                    _logger.warning(
                        f"WebSocket 연결 끊김 - 재연결 시도 중 "
                        f"(backoff={delay:.1f}s). 이 기간 동안 시세/체결 데이터가 누락될 수 있습니다."
                        f"{detail}"
                    )
                except Exception:
                    pass

                jitter = random.uniform(0, delay * 0.1)
                await self._sleep(delay + jitter)
                backoff = delay * 2
                try:
                    self._connected_event.clear()
                except Exception:
                    pass
        self._listen_task = asyncio.create_task(_connection_loop())
        if wait:
            try:
                await asyncio.wait_for(self._connected_event.wait(), timeout=timeout)
            except asyncio.TimeoutError:
                raise RuntimeError("Timeout waiting for websocket connection")
        else:
            await asyncio.sleep(0)

    async def close(self, force: bool = False):
        async with self._ref_lock:
            if not force:
                self._ref_count = max(0, self._ref_count - 1)
                if self._ref_count > 0:
                    return
            elif self._ref_count > 1:
                import logging
                _logger = logging.getLogger("programgarden_finance.real")
                _logger.warning(
                    f"WebSocket force close while ref_count={self._ref_count}. "
                    f"다른 {self._ref_count - 1}개 노드의 실시간 연결이 끊어집니다."
                )

            self._ref_count = 0
        self._stop = True
        if self._listen_task is not None:
            self._listen_task.cancel()
            try:
                await self._listen_task
            except asyncio.CancelledError:
                pass

        pending_sends = [t for t in self._send_tasks if not t.done()]
        if pending_sends:
            try:
                for t in pending_sends:
                    t.cancel()
                await asyncio.gather(*pending_sends, return_exceptions=True)
            except Exception:
                pass
            self._send_tasks.difference_update(pending_sends)
        self._reconnect_pending = False

        if self._ws is not None:
            try:
                await self._ws.close()
            except Exception:
                pass

        self._connected_event.clear()
        self._cleanup_singleton_cache()

    def _cleanup_singleton_cache(self):
        tm_id = id(self._token_manager)
        try:
            from programgarden_finance.ls.overseas_stock import OverseasStock
            if OverseasStock._real_instances.get(tm_id) is self:
                del OverseasStock._real_instances[tm_id]
        except ImportError:
            pass
        try:
            from programgarden_finance.ls.overseas_futureoption import OverseasFutureoption
            if OverseasFutureoption._real_instances.get(tm_id) is self:
                del OverseasFutureoption._real_instances[tm_id]
        except ImportError:
            pass
        try:
            from programgarden_finance.ls.korea_stock import KoreaStock
            if KoreaStock._real_instances.get(tm_id) is self:
                del KoreaStock._real_instances[tm_id]
        except ImportError:
            pass

    def _on_message(self, message_key: str,  listener: Callable[[Any], None]):
        if not self._connected_event.is_set():
            raise RuntimeError("WebSocket is not connected")
        bucket = self._on_message_listeners.setdefault(message_key, [])
        if listener not in bucket:
            bucket.append(listener)

    @staticmethod
    def _dispatch_to_listener(loop: asyncio.AbstractEventLoop, on_message: Callable[[Any], Any], resp: Any) -> None:
        if inspect.iscoroutinefunction(on_message):
            try:
                task = asyncio.create_task(on_message(resp))
            except Exception:
                return

            def _on_done(t: asyncio.Task):
                try:
                    exc = t.exception()
                    if exc is not None:
                        pass
                except asyncio.CancelledError:
                    pass

            task.add_done_callback(_on_done)
        else:
            try:
                loop.run_in_executor(None, on_message, resp)
            except Exception:
                return

    def _on_remove_message(self, message_key: str, listener: Optional[Callable[[Any], Any]] = None):
        if not self._connected_event.is_set():
            raise RuntimeError("WebSocket is not connected")
        bucket = self._on_message_listeners.get(message_key)
        if bucket is not None:
            if listener is None:
                bucket.clear()
            else:
                try:
                    bucket.remove(listener)
                except ValueError:
                    pass
            if not bucket:
                del self._on_message_listeners[message_key]

        if len(self._on_message_listeners) == 0:
            self._as01234_connect = False
            self._remove_real_order()
            self._sc01234_connect = False
            self._remove_real_order_korea()

    def _add_message_symbols(self, symbols: List[str], tr_cd: str):
        if not self._connected_event.is_set():
            raise RuntimeError("WebSocket is not connected")

        if self._ws is None:
            raise RuntimeError("WebSocket is not connected")

        if self._max_subscribe_symbols > 0:
            existing_for_tr = self._subscribed_symbols.get(tr_cd, [])
            new_unique = [
                sym for sym in dict.fromkeys(symbols)
                if sym not in existing_for_tr
            ]
            current_total = self.get_subscription_count()
            projected = current_total + len(new_unique)
            if projected > self._max_subscribe_symbols:
                raise SubscriptionLimitExceeded(
                    f"실시간 구독 종목 수가 연결당 상한({self._max_subscribe_symbols})을 "
                    f"초과합니다: 현재 {current_total}개 구독 + 신규 {len(new_unique)}개 "
                    f"= {projected}개 요청 (tr_cd={tr_cd}). 이 상한은 SDK 의 보수적 기본값이며 "
                    f"LS 공식 수치가 아닙니다. "
                    f"종목 수를 줄이거나 max_subscribe_symbols 를 조정하세요."
                )

        if tr_cd not in self._subscribed_symbols:
            self._subscribed_symbols[tr_cd] = []
        for sym in symbols:
            if sym not in self._subscribed_symbols[tr_cd]:
                self._subscribed_symbols[tr_cd].append(sym)

        for symbol in symbols:

            if tr_cd == "GSC":
                from programgarden_finance.ls.overseas_stock.real.GSC.blocks import GSCRealRequest, GSCRealRequestBody
                req = GSCRealRequest(
                    body=GSCRealRequestBody(
                        tr_key=symbol
                    )
                )
                req.header.tr_type = "3"
            elif tr_cd == "GSH":
                from programgarden_finance.ls.overseas_stock.real.GSH.blocks import GSHRealRequest, GSHRealRequestBody
                req = GSHRealRequest(
                    body=GSHRealRequestBody(
                        tr_key=symbol
                    )
                )
                req.header.tr_type = "3"
            elif tr_cd == "OVC":
                from programgarden_finance.ls.overseas_futureoption.real.OVC.blocks import OVCRealRequest, OVCRealRequestBody
                req = OVCRealRequest(
                    body=OVCRealRequestBody(
                        tr_key=symbol
                    )
                )
                req.header.tr_type = "3"
            elif tr_cd == "OVH":
                from programgarden_finance.ls.overseas_futureoption.real.OVH.blocks import OVHRealRequest, OVHRealRequestBody
                req = OVHRealRequest(
                    body=OVHRealRequestBody(
                        tr_key=symbol
                    )
                )
                req.header.tr_type = "3"
            elif tr_cd == "WOC":
                from programgarden_finance.ls.overseas_futureoption.real.WOC.blocks import WOCRealRequest, WOCRealRequestBody
                req = WOCRealRequest(
                    body=WOCRealRequestBody(
                        tr_key=symbol
                    )
                )
                req.header.tr_type = "3"
            elif tr_cd == "WOH":
                from programgarden_finance.ls.overseas_futureoption.real.WOH.blocks import WOHRealRequest, WOHRealRequestBody
                req = WOHRealRequest(
                    body=WOHRealRequestBody(
                        tr_key=symbol
                    )
                )
                req.header.tr_type = "3"
            elif tr_cd == "S3_":
                from programgarden_finance.ls.korea_stock.real.S3_.blocks import S3_RealRequest, S3_RealRequestBody
                req = S3_RealRequest(
                    body=S3_RealRequestBody(
                        tr_key=symbol
                    )
                )
                req.header.tr_type = "3"
            elif tr_cd == "K3_":
                from programgarden_finance.ls.korea_stock.real.K3_.blocks import K3_RealRequest, K3_RealRequestBody
                req = K3_RealRequest(
                    body=K3_RealRequestBody(
                        tr_key=symbol
                    )
                )
                req.header.tr_type = "3"
            elif tr_cd == "H1_":
                from programgarden_finance.ls.korea_stock.real.H1_.blocks import H1_RealRequest, H1_RealRequestBody
                req = H1_RealRequest(
                    body=H1_RealRequestBody(
                        tr_key=symbol
                    )
                )
                req.header.tr_type = "3"
            elif tr_cd == "HA_":
                from programgarden_finance.ls.korea_stock.real.HA_.blocks import HA_RealRequest, HA_RealRequestBody
                req = HA_RealRequest(
                    body=HA_RealRequestBody(
                        tr_key=symbol
                    )
                )
                req.header.tr_type = "3"
            elif tr_cd == "NS3":
                from programgarden_finance.ls.korea_stock.real.NS3.blocks import NS3RealRequest, NS3RealRequestBody
                req = NS3RealRequest(body=NS3RealRequestBody(tr_key=symbol))
            elif tr_cd == "NH1":
                from programgarden_finance.ls.korea_stock.real.NH1.blocks import NH1RealRequest, NH1RealRequestBody
                req = NH1RealRequest(
                    body=NH1RealRequestBody(
                        tr_key=symbol
                    )
                )
                req.header.tr_type = "3"
            elif tr_cd == "IJ_":
                from programgarden_finance.ls.korea_stock.real.IJ_.blocks import IJ_RealRequest, IJ_RealRequestBody
                req = IJ_RealRequest(
                    body=IJ_RealRequestBody(
                        tr_key=symbol
                    )
                )
                req.header.tr_type = "3"
            elif tr_cd == "DVI":
                from programgarden_finance.ls.korea_stock.real.DVI.blocks import DVIRealRequest, DVIRealRequestBody
                req = DVIRealRequest(
                    body=DVIRealRequestBody(
                        tr_key=symbol
                    )
                )
                req.header.tr_type = "3"
            elif tr_cd == "NVI":
                from programgarden_finance.ls.korea_stock.real.NVI.blocks import NVIRealRequest, NVIRealRequestBody
                req = NVIRealRequest(
                    body=NVIRealRequestBody(
                        tr_key=symbol
                    )
                )
                req.header.tr_type = "3"
            elif tr_cd == "JIF":
                from programgarden_finance.ls.common.real.JIF.blocks import JIFRealRequest, JIFRealRequestBody
                req = JIFRealRequest(
                    body=JIFRealRequestBody(
                        tr_cd="JIF",
                        tr_key="0",
                    )
                )
                req.header.tr_type = "3"
            else:
                continue

            if req is None:
                break

            req.header.token = self._token_manager.access_token

            req = {"header": req.header.model_dump(), "body": req.body.model_dump()}

            self._send_frame(req)

    def _remove_message_symbols(self, symbols: List[str], tr_cd: str):
        if not self._connected_event.is_set():
            raise RuntimeError("WebSocket is not connected")

        if self._ws is None:
            raise RuntimeError("WebSocket is not connected")

        if tr_cd in self._subscribed_symbols:
            for sym in symbols:
                try:
                    self._subscribed_symbols[tr_cd].remove(sym)
                except ValueError:
                    pass
            if not self._subscribed_symbols[tr_cd]:
                del self._subscribed_symbols[tr_cd]

        for symbol in symbols:

            if tr_cd == "GSC":
                from programgarden_finance.ls.overseas_stock.real.GSC.blocks import GSCRealRequest, GSCRealRequestBody
                req = GSCRealRequest(
                    body=GSCRealRequestBody(
                        tr_key=symbol
                    )
                )
                req.header.tr_type = "4"
            elif tr_cd == "GSH":
                from programgarden_finance.ls.overseas_stock.real.GSH.blocks import GSHRealRequest, GSHRealRequestBody
                req = GSHRealRequest(
                    body=GSHRealRequestBody(
                        tr_key=symbol
                    )
                )
                req.header.tr_type = "4"
            elif tr_cd == "OVC":
                from programgarden_finance.ls.overseas_futureoption.real.OVC.blocks import OVCRealRequest, OVCRealRequestBody
                req = OVCRealRequest(
                    body=OVCRealRequestBody(
                        tr_key=symbol
                    )
                )
                req.header.tr_type = "4"
            elif tr_cd == "OVH":
                from programgarden_finance.ls.overseas_futureoption.real.OVH.blocks import OVHRealRequest, OVHRealRequestBody
                req = OVHRealRequest(
                    body=OVHRealRequestBody(
                        tr_key=symbol
                    )
                )
                req.header.tr_type = "4"
            elif tr_cd == "WOC":
                from programgarden_finance.ls.overseas_futureoption.real.WOC.blocks import WOCRealRequest, WOCRealRequestBody
                req = WOCRealRequest(
                    body=WOCRealRequestBody(
                        tr_key=symbol
                    )
                )
                req.header.tr_type = "4"
            elif tr_cd == "WOH":
                from programgarden_finance.ls.overseas_futureoption.real.WOH.blocks import WOHRealRequest, WOHRealRequestBody
                req = WOHRealRequest(
                    body=WOHRealRequestBody(
                        tr_key=symbol
                    )
                )
                req.header.tr_type = "4"
            elif tr_cd == "S3_":
                from programgarden_finance.ls.korea_stock.real.S3_.blocks import S3_RealRequest, S3_RealRequestBody
                req = S3_RealRequest(
                    body=S3_RealRequestBody(
                        tr_key=symbol
                    )
                )
                req.header.tr_type = "4"
            elif tr_cd == "K3_":
                from programgarden_finance.ls.korea_stock.real.K3_.blocks import K3_RealRequest, K3_RealRequestBody
                req = K3_RealRequest(
                    body=K3_RealRequestBody(
                        tr_key=symbol
                    )
                )
                req.header.tr_type = "4"
            elif tr_cd == "H1_":
                from programgarden_finance.ls.korea_stock.real.H1_.blocks import H1_RealRequest, H1_RealRequestBody
                req = H1_RealRequest(
                    body=H1_RealRequestBody(
                        tr_key=symbol
                    )
                )
                req.header.tr_type = "4"
            elif tr_cd == "HA_":
                from programgarden_finance.ls.korea_stock.real.HA_.blocks import HA_RealRequest, HA_RealRequestBody
                req = HA_RealRequest(
                    body=HA_RealRequestBody(
                        tr_key=symbol
                    )
                )
                req.header.tr_type = "4"
            elif tr_cd == "NS3":
                from programgarden_finance.ls.korea_stock.real.NS3.blocks import NS3RealRequest, NS3RealRequestBody
                req = NS3RealRequest(body=NS3RealRequestBody(tr_key=symbol))
                req.header.tr_type = "4"
            elif tr_cd == "NH1":
                from programgarden_finance.ls.korea_stock.real.NH1.blocks import NH1RealRequest, NH1RealRequestBody
                req = NH1RealRequest(
                    body=NH1RealRequestBody(
                        tr_key=symbol
                    )
                )
                req.header.tr_type = "4"
            elif tr_cd == "IJ_":
                from programgarden_finance.ls.korea_stock.real.IJ_.blocks import IJ_RealRequest, IJ_RealRequestBody
                req = IJ_RealRequest(
                    body=IJ_RealRequestBody(
                        tr_key=symbol
                    )
                )
                req.header.tr_type = "4"
            elif tr_cd == "DVI":
                from programgarden_finance.ls.korea_stock.real.DVI.blocks import DVIRealRequest, DVIRealRequestBody
                req = DVIRealRequest(
                    body=DVIRealRequestBody(
                        tr_key=symbol
                    )
                )
                req.header.tr_type = "4"
            elif tr_cd == "NVI":
                from programgarden_finance.ls.korea_stock.real.NVI.blocks import NVIRealRequest, NVIRealRequestBody
                req = NVIRealRequest(
                    body=NVIRealRequestBody(
                        tr_key=symbol
                    )
                )
                req.header.tr_type = "4"
            elif tr_cd == "JIF":
                from programgarden_finance.ls.common.real.JIF.blocks import JIFRealRequest, JIFRealRequestBody
                req = JIFRealRequest(
                    body=JIFRealRequestBody(
                        tr_cd="JIF",
                        tr_key="0",
                    )
                )
                req.header.tr_type = "4"

            if req is None:
                break

            req.header.token = self._token_manager.access_token

            req = {"header": req.header.model_dump(), "body": req.body.model_dump()}

            self._send_frame(req)

    def _account_event_registrations(self) -> List[Tuple[str, Callable[[], None]]]:
        return [
            ("_as01234_connect", self._add_real_order),
            ("_sc01234_connect", self._add_real_order_korea),
        ]

    def _reregister_account_events(self) -> List[str]:
        import logging
        _logger = logging.getLogger("programgarden_finance.real")
        resent: List[str] = []
        for flag, register in self._account_event_registrations():
            if getattr(self, flag, False) is not True:
                continue
            setattr(self, flag, False)
            try:
                register()
            except Exception as exc:
                _logger.error(f"WebSocket 재연결 후 계좌 실시간 재등록 실패 ({flag}): {exc}")
                setattr(self, flag, False)
                continue
            resent.append(flag)
            _logger.info(f"WebSocket 재연결 후 계좌 실시간 재등록: {flag}")
        return resent

    def _add_real_order(self):
        if not self._connected_event.is_set():
            raise RuntimeError("WebSocket is not connected")

        if self._ws is None:
            raise RuntimeError("WebSocket is not connected")

        if self._as01234_connect is False:
            self._as01234_connect = True
            from programgarden_finance.ls.overseas_stock.real.AS1.blocks import AS1RealRequest, AS1RealRequestBody, AS1RealRequestHeader
            req = AS1RealRequest(
                header=AS1RealRequestHeader(
                    token=self._token_manager.access_token,
                    tr_type="1"
                ),
                body=AS1RealRequestBody(
                    tr_cd="AS1",
                    tr_key="",
                )
            )
            req = {"header": req.header.model_dump(), "body": req.body.model_dump()}
            self._send_frame(req)

    def _remove_real_order(self):
        if not self._connected_event.is_set():
            raise RuntimeError("WebSocket is not connected")

        if self._ws is None:
            raise RuntimeError("WebSocket is not connected")

        if self._as01234_connect is True:
            from programgarden_finance.ls.overseas_stock.real.AS1.blocks import AS1RealRequest, AS1RealRequestBody, AS1RealRequestHeader
            req = AS1RealRequest(
                header=AS1RealRequestHeader(
                    token=self._token_manager.access_token,
                    tr_type="2"
                ),
                body=AS1RealRequestBody(
                    tr_cd="",
                    tr_key="",
                )
            )
            req = {"header": req.header.model_dump(), "body": req.body.model_dump()}
            self._send_frame(req)

    def _add_real_order_korea(self):
        if not self._connected_event.is_set():
            raise RuntimeError("WebSocket is not connected")

        if self._ws is None:
            raise RuntimeError("WebSocket is not connected")

        if self._sc01234_connect is False:
            self._sc01234_connect = True
            from programgarden_finance.ls.korea_stock.real.SC1.blocks import SC1RealRequest, SC1RealRequestBody, SC1RealRequestHeader
            req = SC1RealRequest(
                header=SC1RealRequestHeader(
                    token=self._token_manager.access_token,
                    tr_type="1"
                ),
                body=SC1RealRequestBody(
                    tr_cd="SC1",
                    tr_key="",
                )
            )
            req = {"header": req.header.model_dump(), "body": req.body.model_dump()}
            self._send_frame(req)

    def _remove_real_order_korea(self):
        if not self._connected_event.is_set():
            raise RuntimeError("WebSocket is not connected")

        if self._ws is None:
            raise RuntimeError("WebSocket is not connected")

        if self._sc01234_connect is True:
            from programgarden_finance.ls.korea_stock.real.SC1.blocks import SC1RealRequest, SC1RealRequestBody, SC1RealRequestHeader
            req = SC1RealRequest(
                header=SC1RealRequestHeader(
                    token=self._token_manager.access_token,
                    tr_type="2"
                ),
                body=SC1RealRequestBody(
                    tr_cd="",
                    tr_key="",
                )
            )
            req = {"header": req.header.model_dump(), "body": req.body.model_dump()}
            self._send_frame(req)
