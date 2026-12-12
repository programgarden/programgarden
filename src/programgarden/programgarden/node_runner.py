
import uuid
import logging
from typing import Any, Dict, List, Optional

from programgarden.context import ExecutionContext
from programgarden.executor import WorkflowExecutor

logger = logging.getLogger(__name__)

_REALTIME_NODE_TYPES = frozenset({
    "RealAccountNode",
    "OverseasStockRealAccountNode",
    "OverseasFuturesRealAccountNode",
    "KoreaStockRealAccountNode",
    "RealMarketDataNode",
    "OverseasStockRealMarketDataNode",
    "OverseasFuturesRealMarketDataNode",
    "KoreaStockRealMarketDataNode",
    "RealOrderEventNode",
    "OverseasStockRealOrderEventNode",
    "OverseasFuturesRealOrderEventNode",
    "KoreaStockRealOrderEventNode",
})

_BROKER_NODE_TYPES = frozenset({
    "BrokerNode",
    "OverseasStockBrokerNode",
    "OverseasFuturesBrokerNode",
    "KoreaStockBrokerNode",
})

_BROKER_DEPENDENT_NODE_TYPES = frozenset({
    "AccountNode", "OverseasStockAccountNode", "OverseasFuturesAccountNode",
    "OverseasStockOpenOrdersNode", "OverseasFuturesOpenOrdersNode",
    "MarketDataNode", "OverseasStockMarketDataNode", "OverseasFuturesMarketDataNode",
    "OverseasStockFundamentalNode",
    "HistoricalDataNode", "OverseasStockHistoricalDataNode", "OverseasFuturesHistoricalDataNode",
    "SymbolQueryNode", "OverseasStockSymbolQueryNode", "OverseasFuturesSymbolQueryNode",
    "OverseasStockRankingNode",
    "SymbolFilterNode", "MarketUniverseNode", "ScreenerNode",
    "OverseasStockNewOrderNode", "OverseasStockModifyOrderNode", "OverseasStockCancelOrderNode",
    "OverseasFuturesNewOrderNode", "OverseasFuturesModifyOrderNode", "OverseasFuturesCancelOrderNode",
    "KoreaStockAccountNode", "KoreaStockOpenOrdersNode",
    "KoreaStockMarketDataNode", "KoreaStockFundamentalNode",
    "KoreaStockHistoricalDataNode", "KoreaStockSymbolQueryNode", "KoreaStockRankingNode",
    "KoreaStockNewOrderNode", "KoreaStockModifyOrderNode", "KoreaStockCancelOrderNode",
})


class NodeRunner:

    def __init__(
        self,
        credentials: Optional[List[Dict[str, Any]]] = None,
        context_params: Optional[Dict[str, Any]] = None,
        raise_on_error: bool = True,
        allow_code_node: bool = True,
    ):
        from programgarden.run_options import refuse_unsupported
        refuse_unsupported(context_params)
        self._credentials = credentials or []
        self._context_params = context_params if context_params is not None else {}
        self._raise_on_error = raise_on_error
        self._allow_code_node = allow_code_node
        self._workflow_executor = WorkflowExecutor(allow_code_node=allow_code_node)
        self._broker_logged_in: Dict[str, bool] = {}
        self._context: Optional[ExecutionContext] = None

    def _get_or_create_context(self) -> ExecutionContext:
        if self._context is None:
            self._context = ExecutionContext(
                job_id=f"noderunner-{uuid.uuid4().hex[:8]}",
                workflow_id="__standalone__",
                context_params=self._context_params,
                workflow_credentials=self._credentials,
            )
            self._context.allow_code_node = self._allow_code_node
        return self._context

    def _parse_broker_credential(self, credential_id: str) -> Optional[Dict[str, Any]]:
        cred = next(
            (c for c in self._credentials if c.get("credential_id") == credential_id),
            None,
        )
        if not cred:
            return None

        cred_type = cred.get("type", "")
        if not cred_type.startswith("broker_ls_"):
            return None

        product = cred_type.replace("broker_ls_", "")
        data = cred.get("data", {})

        if isinstance(data, list):
            parsed = {}
            for item in data:
                if isinstance(item, dict) and "key" in item:
                    parsed[item["key"]] = item.get("value")
            data = parsed

        paper_trading = data.get("paper_trading", False)

        if product in ("overseas_stock", "korea_stock") and paper_trading:
            logger.warning(f"{product} does not support paper_trading, forcing real mode")
            paper_trading = False

        return {
            "appkey": data.get("appkey", ""),
            "appsecret": data.get("appsecret", ""),
            "paper_trading": paper_trading,
            "product": product,
            "provider": "ls-sec.co.kr",
        }

    async def _ensure_broker_setup(
        self,
        credential_id: str,
        context: ExecutionContext,
    ) -> Dict[str, Any]:
        broker_info = self._parse_broker_credential(credential_id)
        if not broker_info:
            raise ValueError(
                f"Broker credential '{credential_id}' not found or not a broker type. "
                f"Expected type: 'broker_ls_overseas_stock', 'broker_ls_overseas_futures', or 'broker_ls_korea_stock'"
            )

        product = broker_info["product"]
        appkey = broker_info["appkey"]
        appsecret = broker_info["appsecret"]
        paper_trading = broker_info["paper_trading"]

        if not appkey or not appsecret:
            raise ValueError(f"appkey/appsecret not found in credential '{credential_id}'")

        context.set_secret("credential_id", {
            "appkey": appkey,
            "appsecret": appsecret,
            "paper_trading": paper_trading,
        })

        if product not in self._broker_logged_in:
            from programgarden.executor import ensure_ls_login

            ls, success, error = ensure_ls_login(
                appkey=appkey,
                appsecret=appsecret,
                paper_trading=paper_trading,
                context=context,
                node_id="__noderunner__",
                product=product,
                caller_name="NodeRunner",
            )
            if not success:
                raise RuntimeError(f"LS login failed for {product}: {error}")
            self._broker_logged_in[product] = True
            logger.debug(f"LS login success: {product} (paper_trading={paper_trading})")

        connection = {
            "provider": broker_info["provider"],
            "product": product,
            "paper_trading": paper_trading,
            "appkey": appkey,
            "appsecret": appsecret,
        }

        return connection

    async def run(
        self,
        node_type: str,
        *,
        node_id: Optional[str] = None,
        credential_id: Optional[str] = None,
        **config,
    ) -> Dict[str, Any]:
        if node_type in _REALTIME_NODE_TYPES:
            raise ValueError(
                f"'{node_type}'은 실시간(WebSocket) 노드로 단독 실행이 불가합니다. "
                "향후 NodeRunner.subscribe() API로 지원 예정입니다."
            )

        if node_type in _BROKER_NODE_TYPES:
            raise ValueError(
                f"'{node_type}'은 NodeRunner에서 직접 실행할 필요 없습니다. "
                "credential을 전달하면 브로커 로그인이 자동 처리됩니다."
            )

        node_id = node_id or f"{node_type.lower()}-{uuid.uuid4().hex[:6]}"
        context = self._get_or_create_context()

        if credential_id:
            config["credential_id"] = credential_id

        if node_type in _BROKER_DEPENDENT_NODE_TYPES and credential_id:
            connection = await self._ensure_broker_setup(credential_id, context)
            config["connection"] = connection

        result = await self._workflow_executor.execute_node(
            node_id=node_id,
            node_type=node_type,
            config=config,
            context=context,
        )

        if self._raise_on_error and isinstance(result, dict) and "error" in result:
            raise RuntimeError(f"Node '{node_type}' execution failed: {result['error']}")

        return result

    def list_node_types(self) -> List[str]:
        from programgarden_core.registry import NodeTypeRegistry

        registry = NodeTypeRegistry()
        all_types = registry.list_types()
        excluded = _REALTIME_NODE_TYPES | _BROKER_NODE_TYPES
        return [t for t in sorted(all_types) if t not in excluded]

    def get_node_schema(self, node_type: str) -> Optional[Dict[str, Any]]:
        from programgarden_core.registry import NodeTypeRegistry

        registry = NodeTypeRegistry()
        node_class = registry.get(node_type)
        if not node_class:
            return None

        schema = {}
        if hasattr(node_class, "config_schema"):
            schema = node_class.config_schema()
        elif hasattr(node_class, "model_json_schema"):
            schema = node_class.model_json_schema()
        return schema

    async def cleanup(self) -> None:
        self._broker_logged_in.clear()
        self._context = None
        logger.debug("NodeRunner cleanup completed")

    async def __aenter__(self) -> "NodeRunner":
        return self

    async def __aexit__(self, *args) -> None:
        await self.cleanup()
