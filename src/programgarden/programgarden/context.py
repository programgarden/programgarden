
from typing import Optional, Dict, Any, List, Protocol, runtime_checkable, Callable, Awaitable, TYPE_CHECKING, Tuple
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from enum import Enum
from collections import deque
from copy import deepcopy
import asyncio
import logging
import os
import time

from programgarden_core.expression import ExpressionContext
from programgarden_core.bases.listener import (
    ExecutionListener,
    NodeState,
    EdgeState,
    NodeStateEvent,
    EdgeStateEvent,
    LogEvent,
    JobStateEvent,
    DisplayDataEvent,
    WorkflowPnLEvent,
    PositionDetail,
    RiskEvent,
    RestartEvent,
    NotificationEvent,
    NotificationCategory,
    NotificationSeverity,
    LLMStreamEvent,
    TokenUsageEvent,
    AIToolCallEvent,
    OrderFillEvent,
)
from programgarden_core.models.resilience import RetryEvent

logger = logging.getLogger("programgarden.context")

UNKNOWN_FILL_TIME = "unknown"


def _honest_execution_count(metrics, product, order_lifecycle_handler):
    from .order_lifecycle import FUTURES_PRODUCTS

    if (not isinstance(metrics, dict) or order_lifecycle_handler is None
            or product not in FUTURES_PRODUCTS
            or metrics.get("executed_order_count_status") != "available"):
        return metrics
    return {**metrics, "executed_order_count": None,
            "executed_order_count_status": "unavailable",
            "executed_order_count_reason": "local_futures_ledger_not_execution_source"}


@runtime_checkable
class DataProvider(Protocol):

    async def get_price(self, symbol: str) -> Optional[float]:
        ...

    async def get_ohlcv(
        self, symbol: str, period: str, count: int
    ) -> Optional[List[Dict[str, Any]]]:
        ...


@runtime_checkable
class AccountProvider(Protocol):

    async def get_balance(self) -> Dict[str, Any]:
        ...

    async def get_positions(self) -> Dict[str, Any]:
        ...

    async def get_open_orders(self) -> List[Dict[str, Any]]:
        ...


@runtime_checkable
class OrderExecutor(Protocol):

    async def submit_order(
        self,
        symbol: str,
        side: str,
        quantity: int,
        order_type: str = "market",
        price: Optional[float] = None,
    ) -> Dict[str, Any]:
        ...

    async def modify_order(
        self,
        order_id: str,
        price: Optional[float] = None,
        quantity: Optional[int] = None,
    ) -> Dict[str, Any]:
        ...

    async def cancel_order(self, order_id: str) -> Dict[str, Any]:
        ...


@dataclass
class NodeOutput:

    node_id: str
    port_name: str
    value: Any
    timestamp: datetime = field(default_factory=datetime.utcnow)


@dataclass
class WorkflowEvent:
    
    type: str
    source_node_id: str
    data: Any = None
    timestamp: datetime = field(default_factory=datetime.utcnow)
    trigger_nodes: List[str] = field(default_factory=list)


def _risk_event_symbols(event: Any) -> List[str]:
    out: List[str] = []
    if getattr(event, "symbol", None):
        out.append(str(event.symbol))
    details = getattr(event, "details", None)
    if isinstance(details, dict):
        for value in details.values():
            if isinstance(value, list):
                for row in value:
                    symbol = row.get("symbol") if isinstance(row, dict) else None
                    if symbol and str(symbol) not in out:
                        out.append(str(symbol))
    return out


class ExecutionContext:

    def __init__(
        self,
        job_id: str,
        workflow_id: str,
        context_params: Optional[Dict[str, Any]] = None,
        secrets: Optional[Dict[str, Any]] = None,
        workflow_inputs: Optional[Dict[str, Any]] = None,
        workflow_credentials: Optional[List[Dict[str, Any]]] = None,
        resource_context: Optional[Any] = None,
        workflow_edges: Optional[List[Any]] = None,
        workflow_nodes: Optional[Dict[str, Any]] = None,
        storage_dir: Optional[str] = None,
        ls_token_provider: Optional[Any] = None,
        order_lifecycle_handler: Optional[Any] = None,
        execution_key: Optional[str] = None,
        runtime_limits: Optional[Any] = None,
    ):
        from programgarden.run_options import refuse_unsupported
        refuse_unsupported(context_params)
        self.job_id = job_id
        self.workflow_id = workflow_id
        self._storage_dir = storage_dir
        from programgarden.database.db_naming import engine_db_filename
        self.execution_key = execution_key
        self.engine_db_filename = engine_db_filename(
            workflow_id=workflow_id, job_id=job_id, execution_key=execution_key,
        )
        self._startup_reconciled = False
        self._startup_broker_snapshot = None
        self._business_day_notice = None
        self.position_adjustments: List[Dict[str, Any]] = []
        self.context_params = context_params if context_params is not None else {}

        self.ls_token_provider = ls_token_provider
        self.order_lifecycle_handler = order_lifecycle_handler
        self._order_lifecycle_operations: Dict[str, Dict[str, Any]] = {}

        from programgarden.symbol_budget import DEFAULT_RUNTIME_LIMITS, SymbolBudget
        self.runtime_limits = runtime_limits if runtime_limits is not None else DEFAULT_RUNTIME_LIMITS
        self.symbol_budget = SymbolBudget(self.runtime_limits.symbol_caps)
        self._system_notice_keys: set = set()

        self._secrets: Dict[str, Any] = secrets or {}
        
        self._workflow_inputs: Dict[str, Any] = workflow_inputs or {}
        
        self._workflow_credentials: List[Dict[str, Any]] = workflow_credentials or []

        self._outputs: Dict[str, Dict[str, NodeOutput]] = {}

        self._realtime_data: Dict[str, Any] = {}

        self._data_provider: Optional[DataProvider] = None
        self._account_provider: Optional[AccountProvider] = None
        self._order_executor: Optional[OrderExecutor] = None

        self._is_running = False
        self._is_paused = False
        self._is_failed = False
        self._failure_reason: Optional[str] = None

        self._event_handlers: Dict[str, List[callable]] = {}

        try:
            _max_inmem_logs = int(os.getenv("PG_MAX_INMEM_LOGS", "2000"))
        except (TypeError, ValueError):
            _max_inmem_logs = 2000
        self._logs: deque = deque(maxlen=max(_max_inmem_logs, 100))
        
        self._event_queue: asyncio.Queue[WorkflowEvent] = asyncio.Queue()
        
        self._persistent_nodes: Dict[str, Any] = {}
        self._persistent_tasks: Dict[str, asyncio.Task] = {}
        self._schedule_tick_source: Optional[str] = None
        self._persistent_metadata: Dict[str, Dict[str, Any]] = {}
        
        self._order_event_handlers: Dict[str, Dict[str, List[tuple]]] = {}
        self._order_event_real_client: Dict[str, Any] = {}
        self._order_event_masters: Dict[str, Dict[str, Callable]] = {}
        
        self._cleanup_on_flow_end: Dict[str, Any] = {}
        
        self._listeners: List[ExecutionListener] = []
        
        self._workflow_position_tracker: Optional[Any] = None
        self._personal_metrics_cache: Optional[Tuple[tuple, float, dict]] = None
        self._futures_exchange_cache: Optional[Any] = None
        self._workflow_risk_tracker: Optional[Any] = None
        self._workflow_broker_node_id: Optional[str] = None
        self._workflow_product: str = "overseas_stock"

        self._workflow_job: Optional[Any] = None
        
        self._resource_context = resource_context
        
        self._reverse_adj: Dict[str, List[str]] = {}

        self._workflow_nodes_map: Dict[str, Any] = workflow_nodes or {}

        self._iteration_item: Optional[Any] = None
        self._iteration_index: int = 0
        self._iteration_total: int = 0
        self._node_types: Dict[str, str] = {}

        self._risk_halt: bool = False


        self._shutdown: bool = False


        self._authored_node_configs: Dict[str, Dict[str, Any]] = {}

        self._build_dag_index(workflow_edges, workflow_nodes)


    def register_authored_node_configs(self, workflow: Any) -> None:
        from programgarden.binding_provenance import authored_snapshot

        nodes = getattr(workflow, "nodes", None)
        if not isinstance(nodes, dict):
            return
        for node_id, node in nodes.items():
            config = getattr(node, "config", None)
            if not isinstance(config, dict):
                continue
            self._authored_node_configs[node_id] = authored_snapshot(
                getattr(node, "node_type", ""), config, getattr(node, "fields", None),
            )

    def authored_node_config(self, node_id: str) -> Optional[Dict[str, Any]]:
        return self._authored_node_configs.get(node_id)


    def _resolve_db_path(self, db_filename: str) -> str:
        from pathlib import Path

        if self._storage_dir:
            db_dir = Path(self._storage_dir)
            db_dir.mkdir(parents=True, exist_ok=True)
            return str(db_dir / db_filename)

        default = Path("/app/data")
        try:
            default.mkdir(parents=True, exist_ok=True)
            return str(default / db_filename)
        except (PermissionError, OSError):
            fallback = Path("./app/data")
            fallback.mkdir(parents=True, exist_ok=True)
            return str(fallback / db_filename)


    @property
    def is_dry_run(self) -> bool:
        return False

    DRY_RUN_SAMPLE_SIZE_DEFAULT = 3

    @property
    def dry_run_sample_size(self) -> int:
        return 0

    @property
    def dry_run_sampling_active(self) -> bool:
        return False

    def record_dry_run_sampling(self, node_id: str, n: int, k: int) -> None:
        return None

    def get_dry_run_sampling(self) -> Dict[str, Any]:
        return {"applied": False, "k": 0, "nodes": []}

    @property
    def is_deep_validate(self) -> bool:
        return False

    def get_deep_fixture(self, node_id: str, node_type: str) -> Optional[Dict[str, Any]]:
        return None

    def record_deep_unresolved_binding(self, node_id: str, expression: str, reason: str) -> None:
        return None

    def get_deep_unresolved_bindings(self) -> List[Dict[str, str]]:
        return []


    def _build_dag_index(
        self,
        edges: Optional[List[Any]],
        nodes: Optional[Dict[str, Any]],
    ) -> None:
        if edges:
            for edge in edges:
                if hasattr(edge, 'from_node_id'):
                    from_node = edge.from_node_id
                    to_node = edge.to_node_id
                else:
                    from_node = edge.get("from") or edge.get("from_node_id")
                    to_node = edge.get("to") or edge.get("to_node_id")
                
                if to_node and from_node:
                    if to_node not in self._reverse_adj:
                        self._reverse_adj[to_node] = []
                    self._reverse_adj[to_node].append(from_node)
        
        if nodes:
            for node_id, node_data in nodes.items():
                if hasattr(node_data, 'node_type'):
                    self._node_types[node_id] = node_data.node_type
                else:
                    self._node_types[node_id] = node_data.get("type", "")


    def find_parent_outputs(
        self,
        current_node_id: str,
        target_node_type: str,
    ) -> List[Tuple[str, int, Dict[str, Any]]]:
        if not self._reverse_adj:
            legacy_result = self.get_upstream_output(target_node_type)
            if legacy_result:
                return [("unknown", 0, legacy_result)]
            return []
        
        results: List[Tuple[str, int, Dict[str, Any]]] = []
        found_nodes: set = set()
        visited = set()
        queue = deque([(current_node_id, 0)])
        
        while queue:
            node_id, distance = queue.popleft()
            if node_id in visited:
                continue
            visited.add(node_id)
            
            for parent_id in self._reverse_adj.get(node_id, []):
                parent_distance = distance + 1
                
                if self._node_types.get(parent_id) == target_node_type:
                    if parent_id not in found_nodes:
                        outputs = self._outputs.get(parent_id, {})
                        if outputs:
                            output_dict = {port: out.value for port, out in outputs.items()}
                            results.append((parent_id, parent_distance, output_dict))
                            found_nodes.add(parent_id)
                
                if parent_id not in visited:
                    queue.append((parent_id, parent_distance))
        
        results.sort(key=lambda x: x[1])
        return results

    def find_parent_output(
        self,
        current_node_id: str,
        target_node_type: str,
    ) -> Optional[Dict[str, Any]]:
        results = self.find_parent_outputs(current_node_id, target_node_type)
        return results[0][2] if results else None


    def set_data_provider(self, provider: DataProvider) -> None:
        self._data_provider = provider

    def set_account_provider(self, provider: AccountProvider) -> None:
        self._account_provider = provider

    def set_order_executor(self, executor: OrderExecutor) -> None:
        self._order_executor = executor


    def get_secret(self, key: str) -> Optional[Any]:
        return self._secrets.get(key)

    def set_secret(self, key: str, value: Any) -> None:
        self._secrets[key] = value

    def get_credential(self, credential_id: str = "credential_id") -> Optional[Dict[str, Any]]:
        return self._secrets.get(credential_id)

    def get_workflow_credential(self, credential_id: str) -> Optional[Dict[str, Any]]:
        cred_ref = next(
            (c for c in self._workflow_credentials if c.get("credential_id") == credential_id),
            None
        )
        if not cred_ref:
            return None

        data = cred_ref.get("data", [])

        if isinstance(data, dict):
            return data if data else None

        if isinstance(data, list):
            result = {}
            for item in data:
                if isinstance(item, dict) and "key" in item:
                    key = item["key"]
                    value = item.get("value")
                    if value is not None:
                        result[key] = value
            if result:
                return result

        return None

    def has_secret(self, key: str) -> bool:
        return key in self._secrets


    def set_output(
        self,
        node_id: str,
        port_name: str,
        value: Any,
    ) -> None:
        if node_id not in self._outputs:
            self._outputs[node_id] = {}

        self._outputs[node_id][port_name] = NodeOutput(
            node_id=node_id,
            port_name=port_name,
            value=value,
        )

    def get_output(
        self,
        node_id: str,
        port_name: Optional[str] = None,
    ) -> Optional[Any]:
        node_outputs = self._outputs.get(node_id, {})

        if port_name:
            output = node_outputs.get(port_name)
            return output.value if output else None

        if node_outputs:
            first_output = list(node_outputs.values())[0]
            return first_output.value

        return None

    def get_all_outputs(self, node_id: str) -> Dict[str, Any]:
        node_outputs = self._outputs.get(node_id, {})
        return {port: output.value for port, output in node_outputs.items()}

    def get_upstream_output(self, node_type: str) -> Optional[Dict[str, Any]]:
        for node_id, outputs in self._outputs.items():
            node_id_lower = node_id.lower()
            type_lower = node_type.lower().replace("node", "")
            
            if type_lower in node_id_lower or node_id.endswith(node_type):
                return {port: output.value for port, output in outputs.items()}
        
        return None

    def get_input(
        self,
        from_node_id: str,
        from_port: Optional[str],
    ) -> Optional[Any]:
        return self.get_output(from_node_id, from_port)


    def update_realtime_data(self, key: str, value: Any) -> None:
        self._realtime_data[key] = value

    def get_realtime_data(self, key: str) -> Optional[Any]:
        return self._realtime_data.get(key)


    async def get_price(self, symbol: str) -> Optional[float]:
        if self._data_provider:
            return await self._data_provider.get_price(symbol)
        return None

    async def get_ohlcv(
        self,
        symbol: str,
        period: str = "1d",
        count: int = 100,
    ) -> Optional[List[Dict[str, Any]]]:
        if self._data_provider:
            return await self._data_provider.get_ohlcv(symbol, period, count)
        return None

    async def get_balance(self) -> Dict[str, Any]:
        if self._account_provider:
            return await self._account_provider.get_balance()
        return {}

    async def get_positions(self) -> Dict[str, Any]:
        if self._account_provider:
            return await self._account_provider.get_positions()
        return {}

    async def get_open_orders(self) -> List[Dict[str, Any]]:
        if self._account_provider:
            return await self._account_provider.get_open_orders()
        return []


    async def submit_order(
        self,
        symbol: str,
        side: str,
        quantity: int,
        order_type: str = "market",
        price: Optional[float] = None,
    ) -> Dict[str, Any]:
        if self._order_executor:
            return await self._order_executor.submit_order(
                symbol=symbol,
                side=side,
                quantity=quantity,
                order_type=order_type,
                price=price,
            )
        return {"error": "Order executor not configured"}

    async def modify_order(
        self,
        order_id: str,
        price: Optional[float] = None,
        quantity: Optional[int] = None,
    ) -> Dict[str, Any]:
        if self._order_executor:
            return await self._order_executor.modify_order(
                order_id=order_id,
                price=price,
                quantity=quantity,
            )
        return {"error": "Order executor not configured"}

    async def cancel_order(self, order_id: str) -> Dict[str, Any]:
        if self._order_executor:
            return await self._order_executor.cancel_order(order_id)
        return {"error": "Order executor not configured"}


    @property
    def secrets(self) -> Dict[str, Any]:
        return self._secrets

    @property
    def is_running(self) -> bool:
        return self._is_running

    @property
    def is_paused(self) -> bool:
        return self._is_paused

    @property
    def is_failed(self) -> bool:
        return self._is_failed

    @property
    def failure_reason(self) -> Optional[str]:
        return self._failure_reason

    def start(self) -> None:
        self._is_running = True
        self._is_paused = False
        self._is_failed = False
        self._failure_reason = None

    def pause(self) -> None:
        self._is_paused = True

    def resume(self) -> None:
        self._is_paused = False

    @property
    def is_shutdown(self) -> bool:
        return self._shutdown

    def stop(self) -> None:
        self._is_running = False
        self._shutdown = True

    def fail(self, reason: str) -> None:
        self._is_failed = True
        self._is_running = False
        self._failure_reason = reason
        self.log("error", f"Job failed: {reason}")


    async def emit_event(
        self,
        event_type: str,
        source_node_id: str,
        data: Any = None,
        trigger_nodes: Optional[List[str]] = None,
    ) -> None:
        if self._shutdown:
            return
        event = WorkflowEvent(
            type=event_type,
            source_node_id=source_node_id,
            data=data,
            trigger_nodes=trigger_nodes or [],
        )
        await self._event_queue.put(event)

    async def wait_for_event(self, timeout: Optional[float] = None) -> Optional[WorkflowEvent]:
        try:
            if timeout:
                return await asyncio.wait_for(
                    self._event_queue.get(),
                    timeout=timeout,
                )
            return await self._event_queue.get()
        except asyncio.TimeoutError:
            return None

    def has_pending_events(self) -> bool:
        return not self._event_queue.empty()


    def register_persistent(self, node_id: str, tracker: Any, metadata: Optional[Dict[str, Any]] = None) -> None:
        self._persistent_nodes[node_id] = tracker
        if metadata:
            self._persistent_metadata[node_id] = metadata
        logger.debug(f"Registered persistent node: {node_id}, metadata={metadata}")

    def get_persistent(self, node_id: str) -> Optional[Any]:
        return self._persistent_nodes.get(node_id)

    def has_persistent(self, node_id: str) -> bool:
        return node_id in self._persistent_nodes
    
    def get_persistent_metadata(self, node_id: str, key: str) -> Optional[Any]:
        metadata = self._persistent_metadata.get(node_id, {})
        return metadata.get(key)
    
    def set_node_state(self, node_id: str, key: str, value: Any) -> None:
        if node_id not in self._persistent_metadata:
            self._persistent_metadata[node_id] = {}
        self._persistent_metadata[node_id][key] = value
        logger.debug(f"Node state set: {node_id}.{key}")
    
    def get_node_state(self, node_id: str, key: str) -> Optional[Any]:
        return self.get_persistent_metadata(node_id, key)
    
    def emit_realtime_update(self, node_id: str, data: Dict[str, Any]) -> None:
        logger.debug(f"Realtime update from {node_id}: {data}")
        
        if self._listeners:
            log_event = LogEvent(
                job_id=self._job_id or "",
                node_id=node_id,
                level="debug",
                message=f"Realtime: {data.get('symbol', '')} price={data.get('price', '')} vol={data.get('volume', '')}",
                data=data,
            )
            for listener in self._listeners:
                try:
                    result = listener.on_log(log_event)
                    if asyncio.iscoroutine(result):
                        asyncio.ensure_future(result)
                except Exception as e:
                    logger.warning(f"Error notifying listener of realtime update: {e}")
        
    
    async def cleanup_persistent(self, node_id: str) -> None:
        tracker = self._persistent_nodes.pop(node_id, None)
        if tracker:
            try:
                if hasattr(tracker, 'stop'):
                    if asyncio.iscoroutinefunction(tracker.stop):
                        await tracker.stop()
                    else:
                        tracker.stop()
                logger.debug(f"Stopped persistent node: {node_id}")
            except Exception as e:
                logger.warning(f"Error stopping persistent node {node_id}: {e}")
        
        task = self._persistent_tasks.pop(node_id, None)
        if task and not task.done():
            task.cancel()
            try:
                await task
            except asyncio.CancelledError:
                pass
            logger.debug(f"Cancelled persistent task: {node_id}")
        
        self._persistent_metadata.pop(node_id, None)
        
        self._remove_order_event_handler(node_id)

    def register_persistent_task(self, node_id: str, task: asyncio.Task) -> None:
        self._persistent_tasks[node_id] = task

    
    def register_order_event_handler(
        self,
        product: str,
        tr_cd: str,
        node_id: str,
        event_filter: str,
        handler: Callable,
    ) -> None:
        if product not in self._order_event_handlers:
            self._order_event_handlers[product] = {}
        if tr_cd not in self._order_event_handlers[product]:
            self._order_event_handlers[product][tr_cd] = []
        
        self._order_event_handlers[product][tr_cd] = [
            h for h in self._order_event_handlers[product][tr_cd]
            if h[0] != node_id
        ]
        
        self._order_event_handlers[product][tr_cd].append((node_id, event_filter, handler))
        logger.debug(f"Registered order event handler: product={product}, tr_cd={tr_cd}, node_id={node_id}, filter={event_filter}")
    
    def _remove_order_event_handler(self, node_id: str) -> None:
        for product in self._order_event_handlers:
            for tr_cd in self._order_event_handlers[product]:
                self._order_event_handlers[product][tr_cd] = [
                    h for h in self._order_event_handlers[product][tr_cd]
                    if h[0] != node_id
                ]
    
    def get_order_event_handlers(self, product: str, tr_cd: str) -> List[tuple]:
        if product not in self._order_event_handlers:
            return []
        if tr_cd not in self._order_event_handlers[product]:
            return []
        return self._order_event_handlers[product][tr_cd]
    
    def has_order_event_subscription(self, product: str) -> bool:
        return product in self._order_event_real_client
    
    def set_order_event_real_client(self, product: str, real_client: Any) -> None:
        self._order_event_real_client[product] = real_client
    
    def get_order_event_real_client(self, product: str) -> Optional[Any]:
        return self._order_event_real_client.get(product)

    def set_order_event_masters(self, product: str, masters: Dict[str, Callable]) -> None:
        self._order_event_masters[product] = dict(masters)

    def get_order_event_masters(self, product: str) -> Dict[str, Callable]:
        return dict(self._order_event_masters.get(product, {}))

    async def cleanup_persistent_nodes(self) -> None:
        self._shutdown = True
        await asyncio.sleep(0)

        for node_id in list(self._persistent_metadata.keys()):
            metadata = self._persistent_metadata.get(node_id, {})
            subscribe_symbols = metadata.get("subscribe_symbols", [])

            gsc = metadata.get("gsc")
            if gsc and subscribe_symbols:
                try:
                    gsc.remove_gsc_symbols(symbols=subscribe_symbols)
                    logger.debug(f"Removed GSC subscription for {node_id}: {subscribe_symbols}")
                except Exception as e:
                    logger.warning(f"Error removing GSC symbols for {node_id}: {e}")
                try:
                    gsc.on_remove_gsc_message()
                except RuntimeError:
                    logger.debug(f"GSC callback already detached (WebSocket disconnected): {node_id}")
                except Exception as e:
                    logger.warning(f"Failed to remove GSC callback for {node_id}: {e}")

            ovc = metadata.get("ovc")
            if ovc and subscribe_symbols:
                try:
                    ovc.remove_ovc_symbols(symbols=subscribe_symbols)
                    logger.debug(f"Removed OVC subscription for {node_id}: {subscribe_symbols}")
                except Exception as e:
                    logger.warning(f"Error removing OVC symbols for {node_id}: {e}")
                try:
                    ovc.on_remove_ovc_message()
                except RuntimeError:
                    logger.debug(f"OVC callback already detached (WebSocket disconnected): {node_id}")
                except Exception as e:
                    logger.warning(f"Failed to remove OVC callback for {node_id}: {e}")

            s3 = metadata.get("s3")
            if s3 and subscribe_symbols:
                try:
                    s3.remove_s3__symbols(symbols=subscribe_symbols)
                    logger.debug(f"Removed S3_ subscription for {node_id}: {subscribe_symbols}")
                except Exception as e:
                    logger.warning(f"Error removing S3_ symbols for {node_id}: {e}")
                try:
                    s3.on_remove_s3__message()
                except RuntimeError:
                    logger.debug(f"S3_ callback already detached: {node_id}")
                except Exception as e:
                    logger.warning(f"Failed to remove S3_ callback for {node_id}: {e}")

            k3 = metadata.get("k3")
            if k3 and subscribe_symbols:
                try:
                    k3.remove_k3__symbols(symbols=subscribe_symbols)
                    logger.debug(f"Removed K3_ subscription for {node_id}: {subscribe_symbols}")
                except Exception as e:
                    logger.warning(f"Error removing K3_ symbols for {node_id}: {e}")
                try:
                    k3.on_remove_k3__message()
                except RuntimeError:
                    logger.debug(f"K3_ callback already detached: {node_id}")
                except Exception as e:
                    logger.warning(f"Failed to remove K3_ callback for {node_id}: {e}")

        for product, real_client in self._order_event_real_client.items():
            masters = self._order_event_masters.get(product) or {}
            if masters:
                for stream, master in masters.items():
                    try:
                        client = getattr(real_client, stream)()
                        remover = getattr(client, f"on_remove_{stream.lower()}_message")
                        try:
                            remover(master)
                        except TypeError:
                            remover()
                            logger.warning(
                                f"SDK on_remove_{stream.lower()}_message accepts no listener — "
                                f"removed the whole {stream} key for {product} (ledger listener may be gone)"
                            )
                        logger.debug(f"Removed {stream} master callback for {product}")
                    except RuntimeError:
                        logger.debug(f"{stream} order event callback already detached for {product}")
                    except (AttributeError, Exception) as e:
                        logger.warning(f"Failed to remove {stream} order event callback for {product}: {e}")
                continue
            try:
                if product == "overseas_stock":
                    real_client.AS0().on_remove_as0_message()
                    logger.debug(f"Removed AS0 master callback for {product}")
                elif product == "overseas_futures":
                    for tr_name, remove_method in [
                        ("TC1", "on_remove_tc1_message"),
                        ("TC2", "on_remove_tc2_message"),
                        ("TC3", "on_remove_tc3_message"),
                    ]:
                        try:
                            getattr(getattr(real_client, tr_name)(), remove_method)()
                            logger.debug(f"Removed {tr_name} master callback for {product}")
                        except (RuntimeError, AttributeError):
                            pass
                elif product == "korea_stock":
                    real_client.SC0().on_remove_sc0_message()
                    logger.debug(f"Removed SC0 master callback for {product}")
            except RuntimeError:
                logger.debug(f"Order event callback already detached for {product}")
            except Exception as e:
                logger.warning(f"Failed to remove order event callback for {product}: {e}")

        self._order_event_handlers.clear()
        self._order_event_real_client.clear()
        self._order_event_masters.clear()

        for node_id, tracker in self._persistent_nodes.items():
            try:
                if hasattr(tracker, 'stop'):
                    if asyncio.iscoroutinefunction(tracker.stop):
                        await tracker.stop()
                    else:
                        tracker.stop()
                    logger.debug(f"Stopped persistent node: {node_id}")

                if hasattr(tracker, 'close'):
                    if asyncio.iscoroutinefunction(tracker.close):
                        await tracker.close()
                    else:
                        tracker.close()
                    logger.debug(f"Closed persistent node: {node_id}")
            except Exception as e:
                logger.warning(f"Error stopping persistent node {node_id}: {e}")

        for node_id, task in self._persistent_tasks.items():
            if not task.done():
                task.cancel()
                try:
                    await task
                except asyncio.CancelledError:
                    pass
                logger.debug(f"Cancelled persistent task: {node_id}")

        while not self._event_queue.empty():
            try:
                self._event_queue.get_nowait()
            except asyncio.QueueEmpty:
                break

        self._persistent_nodes.clear()
        self._persistent_tasks.clear()
        self._persistent_metadata.clear()
        logger.debug("All persistent nodes cleaned up")


    def register_cleanup_on_flow_end(self, node_id: str, tracker: Any) -> None:
        self._cleanup_on_flow_end[node_id] = tracker
        logger.debug(f"Registered cleanup_on_flow_end node: {node_id}")

    async def cleanup_flow_end_nodes(self) -> None:
        if not self._cleanup_on_flow_end:
            return
        
        logger.debug(f"Cleaning up {len(self._cleanup_on_flow_end)} flow-end nodes")
        
        for node_id, tracker in self._cleanup_on_flow_end.items():
            try:
                if hasattr(tracker, 'stop'):
                    if asyncio.iscoroutinefunction(tracker.stop):
                        await tracker.stop()
                    else:
                        tracker.stop()
                logger.debug(f"Stopped flow-end node: {node_id}")
            except Exception as e:
                logger.warning(f"Error stopping flow-end node {node_id}: {e}")
        
        self._cleanup_on_flow_end.clear()


    def on(self, event_type: str, handler: callable) -> None:
        if event_type not in self._event_handlers:
            self._event_handlers[event_type] = []
        self._event_handlers[event_type].append(handler)

    async def emit(self, event_type: str, data: Any = None) -> None:
        handlers = self._event_handlers.get(event_type, [])
        for handler in handlers:
            if asyncio.iscoroutinefunction(handler):
                await handler(data)
            else:
                handler(data)


    def add_listener(self, listener: ExecutionListener) -> None:
        self._listeners.append(listener)

    def remove_listener(self, listener: ExecutionListener) -> None:
        if listener in self._listeners:
            self._listeners.remove(listener)

    def set_listeners(self, listeners: Optional[List[ExecutionListener]]) -> None:
        self._listeners = list(listeners) if listeners else []

    async def cleanup_listeners(self) -> None:
        if not self._listeners:
            return

        for listener in self._listeners:
            try:
                if hasattr(listener, 'close'):
                    if asyncio.iscoroutinefunction(listener.close):
                        await listener.close()
                    else:
                        listener.close()
                elif hasattr(listener, 'dispose'):
                    if asyncio.iscoroutinefunction(listener.dispose):
                        await listener.dispose()
                    else:
                        listener.dispose()
            except Exception as e:
                logger.warning(f"Error cleaning up listener {type(listener).__name__}: {e}")

        self._listeners.clear()
        logger.debug("All listeners cleaned up")

    def set_workflow_job(self, job: Any) -> None:
        self._workflow_job = job


    def check_order_already_submitted(
        self,
        node_id: str,
        item: Optional[Any] = None,
    ) -> Optional[Any]:
        job = self._workflow_job
        if job is None:
            return None
        if getattr(job, '_realtime_order_dispatch', False):
            return None
        check_fn = getattr(job, 'check_order_already_submitted', None)
        if check_fn is None:
            return None
        cycle = getattr(job, '_order_cycle', 0)
        try:
            return check_fn(node_id=node_id, cycle=cycle, item=item)
        except Exception:
            return None

    def record_order_submitted(
        self,
        node_id: str,
        order_result: Any,
        item: Optional[Any] = None,
    ) -> None:
        job = self._workflow_job
        if job is None:
            return
        record_fn = getattr(job, 'record_order_submitted', None)
        if record_fn is None:
            return
        cycle = getattr(job, '_order_cycle', 0)
        try:
            record_fn(node_id=node_id, cycle=cycle, item=item, order_result=order_result)
        except Exception:
            pass

    async def notify_node_state(
        self,
        node_id: str,
        node_type: str,
        state: NodeState,
        outputs: Optional[Dict[str, Any]] = None,
        error: Optional[str] = None,
        duration_ms: Optional[float] = None,
        warnings: Optional[List[str]] = None,
    ) -> None:
        logger.debug(f"📡 notify_node_state: {node_id} ({node_type}) → {state.value}")

        if not self._listeners:
            logger.warning(f"⚠️ No listeners registered for node state notification!")
            return

        event = NodeStateEvent(
            job_id=self.job_id,
            node_id=node_id,
            node_type=node_type,
            state=state,
            outputs=self._sanitize_outputs(outputs),
            error=error,
            duration_ms=duration_ms,
            warnings=warnings,
        )
        
        for listener in self._listeners:
            try:
                await listener.on_node_state_change(event)
            except Exception as e:
                logger.warning(f"Listener error on_node_state_change: {e}")
        
        await asyncio.sleep(0)

    async def notify_edge_state(
        self,
        from_node_id: str,
        from_port: str,
        to_node_id: str,
        to_port: str,
        state: EdgeState,
        data: Any = None,
    ) -> None:
        logger.debug(f"📡 notify_edge_state: {from_node_id}.{from_port} → {to_node_id}.{to_port} ({state.value})")
        
        if not self._listeners:
            return
        
        data_preview = None
        if data is not None:
            if isinstance(data, str):
                s = data
            elif isinstance(data, (list, tuple)):
                s = str(data[:5])
            elif isinstance(data, dict):
                s = str(dict(list(data.items())[:5]))
            else:
                s = str(data)
            data_preview = (s[:200] + "...") if len(s) > 200 else s
        
        event = EdgeStateEvent(
            job_id=self.job_id,
            from_node_id=from_node_id,
            from_port=from_port,
            to_node_id=to_node_id,
            to_port=to_port,
            state=state,
            data_preview=data_preview,
        )
        
        for listener in self._listeners:
            try:
                await listener.on_edge_state_change(event)
            except Exception as e:
                logger.warning(f"Listener error on_edge_state_change: {e}")
        
        await asyncio.sleep(0)

    async def notify_log(
        self,
        level: str,
        message: str,
        node_id: Optional[str] = None,
        data: Optional[Dict[str, Any]] = None,
    ) -> None:
        if not self._listeners:
            return
        
        event = LogEvent(
            job_id=self.job_id,
            level=level,
            message=message,
            node_id=node_id,
            data=data,
        )
        
        for listener in self._listeners:
            try:
                await listener.on_log(event)
            except Exception as e:
                logger.warning(f"Listener error on_log: {e}")
        
        await asyncio.sleep(0)

    async def notify_job_state(self, state: str, stats: Optional[Dict[str, Any]] = None) -> None:
        if not self._listeners:
            return
        
        event = JobStateEvent(
            job_id=self.job_id,
            state=state,
            stats=stats,
        )
        
        for listener in self._listeners:
            try:
                await listener.on_job_state_change(event)
            except Exception as e:
                logger.warning(f"Listener error on_job_state_change: {e}")
        
        await asyncio.sleep(0)

    async def notify_output_update(
        self,
        node_id: str,
        node_type: str,
        outputs: Dict[str, Any],
    ) -> None:
        if self._shutdown:
            return

        logger.debug(f"📡 notify_output_update: {node_id} outputs={list(outputs.keys())}")

        if not self._listeners:
            return
        
        event = NodeStateEvent(
            job_id=self.job_id,
            node_id=node_id,
            node_type=node_type,
            state=NodeState.RUNNING,
            outputs=self._sanitize_outputs(outputs),
            error=None,
            duration_ms=None,
        )
        
        for listener in self._listeners:
            try:
                await listener.on_node_state_change(event)
            except Exception as e:
                logger.warning(f"Listener error on_output_update: {e}")

    async def notify_display_data(
        self,
        node_id: str,
        chart_type: str,
        title: Optional[str],
        data: Any,
        x_label: Optional[str] = None,
        y_label: Optional[str] = None,
        options: Optional[Dict[str, Any]] = None,
        data_schema: Optional[Dict[str, Any]] = None,
    ) -> None:
        logger.debug(f"📡 notify_display_data: {node_id} ({chart_type})")

        if not self._listeners:
            return

        event = DisplayDataEvent(
            job_id=self.job_id,
            node_id=node_id,
            chart_type=chart_type,
            title=title,
            data=data,
            x_label=x_label,
            y_label=y_label,
            options=options,
            data_schema=data_schema,
        )
        
        for listener in self._listeners:
            try:
                if hasattr(listener, 'on_display_data'):
                    await listener.on_display_data(event)
            except Exception as e:
                logger.warning(f"Listener error on_display_data: {e}")

    async def notify_retry(self, event: RetryEvent) -> None:
        if not self._listeners:
            return

        for listener in self._listeners:
            try:
                if hasattr(listener, 'on_retry'):
                    await listener.on_retry(event)
            except Exception as e:
                logger.warning(f"Listener error on_retry: {e}")

    async def notify_system_notice(
        self, code: str, message: str, data: Optional[Dict[str, Any]] = None,
        dedupe_key: Optional[Any] = None,
    ) -> bool:
        if dedupe_key is not None:
            if dedupe_key in self._system_notice_keys:
                return False
            self._system_notice_keys.add(dedupe_key)
        payload = dict(data or {})
        for listener in self._listeners:
            hook = getattr(listener, "on_system_notice", None)
            if hook is None:
                continue
            try:
                result = hook(code=code, message=message, data=payload)
                if asyncio.iscoroutine(result):
                    await result
            except Exception as e:
                logger.warning(f"Listener error on_system_notice: {e}")
        return True

    async def notify_llm_stream(self, event: LLMStreamEvent) -> None:
        if not self._listeners:
            return
        for listener in self._listeners:
            try:
                if hasattr(listener, 'on_llm_stream'):
                    await listener.on_llm_stream(event)
            except Exception as e:
                logger.warning(f"Listener error on_llm_stream: {e}")

    async def notify_token_usage(self, event: TokenUsageEvent) -> None:
        if not self._listeners:
            return
        for listener in self._listeners:
            try:
                if hasattr(listener, 'on_token_usage'):
                    await listener.on_token_usage(event)
            except Exception as e:
                logger.warning(f"Listener error on_token_usage: {e}")

    async def notify_ai_tool_call(self, event: AIToolCallEvent) -> None:
        if not self._listeners:
            return
        for listener in self._listeners:
            try:
                if hasattr(listener, 'on_ai_tool_call'):
                    await listener.on_ai_tool_call(event)
            except Exception as e:
                logger.warning(f"Listener error on_ai_tool_call: {e}")

    @property
    def is_risk_halted(self) -> bool:
        return self._risk_halt

    async def notify_restart(self, event: RestartEvent) -> None:
        if not self._listeners:
            return
        for listener in self._listeners:
            try:
                if hasattr(listener, 'on_restart'):
                    await listener.on_restart(event)
            except Exception as e:
                logger.warning(f"Listener error on_restart: {e}")

    async def notify_risk_event(self, event: RiskEvent) -> None:
        if event.severity == "critical" and getattr(event, "action_hint", "advisory") == "halt_orders":
            self._risk_halt = True
            logger.warning(
                f"RISK HALT activated: {event.event_type} - 모든 주문 실행이 중단됩니다."
            )

        if not self._listeners:
            return
        for listener in self._listeners:
            try:
                if hasattr(listener, 'on_risk_event'):
                    await listener.on_risk_event(event)
            except Exception as e:
                logger.warning(f"Listener error on_risk_event: {e}")

        from programgarden.paper_futures_business_date import INFORMATIONAL_BROKER_EVENT_TYPES
        if event.event_type in INFORMATIONAL_BROKER_EVENT_TYPES:
            return

        try:
            risk_sev = NotificationSeverity.CRITICAL if event.severity == "critical" else (
                NotificationSeverity.WARNING if event.severity == "warning" else NotificationSeverity.INFO
            )
            symbol_tag = f" [{event.symbol}]" if event.symbol else ""
            await self.notify_notification(NotificationEvent(
                job_id=self.job_id,
                category=NotificationCategory.RISK_ALERT,
                severity=risk_sev,
                title=f"Risk {event.severity}: {event.event_type}{symbol_tag}",
                message=str(event.details),
                data={
                    "code": event.event_type,
                    "event_type": event.event_type,
                    "severity": event.severity,
                    "symbol": event.symbol,
                    "symbols": _risk_event_symbols(event),
                    "exchange": event.exchange,
                    "details": event.details,
                    "action_hint": event.action_hint,
                },
            ))
        except Exception as e:
            logger.warning(f"Failed to wrap risk_event as notification: {e}")

    async def notify_notification(self, event: NotificationEvent) -> None:
        if not self._listeners:
            return
        for listener in self._listeners:
            try:
                if hasattr(listener, 'on_notification'):
                    await listener.on_notification(event)
            except Exception as e:
                logger.warning(f"Listener error on_notification: {e}")

    async def send_notification(
        self,
        category: NotificationCategory,
        severity: NotificationSeverity,
        title: str,
        message: str,
        node_id: Optional[str] = None,
        node_type: Optional[str] = None,
        data: Optional[Dict[str, Any]] = None,
    ) -> None:
        event = NotificationEvent(
            job_id=self.job_id,
            category=category,
            severity=severity,
            title=title,
            message=message,
            node_id=node_id,
            node_type=node_type,
            data=data or {},
        )
        await self.notify_notification(event)

    async def notify_workflow_pnl(
        self,
        broker_node_id: str,
        product: str,
        provider: str,
        current_prices: Dict[str, float],
        account_positions: Optional[Dict[str, Any]],
        currency: Optional[str] = "USD",
        account_valuation: Optional[Dict[str, Any]] = None,
        account_snapshot: Optional[Dict[str, Any]] = None,
        account_daily_snapshots: Optional[Dict[str, Any]] = None,
    ) -> None:
        if not self._listeners:
            return

        if self._workflow_risk_tracker and current_prices:
            for symbol, price in current_prices.items():
                self._workflow_risk_tracker.update_price(
                    symbol=symbol,
                    exchange="",
                    price=price,
                )

        from datetime import timezone
        now = datetime.now(timezone.utc)
        workflow_start = None
        elapsed_days = None
        
        if self._workflow_job is not None:
            workflow_start = getattr(self._workflow_job, 'workflow_start_datetime', None)
            if workflow_start:
                elapsed_days = (now - workflow_start).days
        
        base_workflow_result = self._calculate_workflow_pnl(
            current_prices=current_prices,
            all_positions=account_positions,
            product=product,
            start_date=None,
        )
        from .valuation import workflow_valuation_snapshot

        workflow_valuation = workflow_valuation_snapshot(
            base_workflow_result,
            account_positions if account_positions is not None else ({} if account_valuation else None),
            now, product)
        
        account_result = self._calculate_account_pnl(
            account_positions=account_positions,
            start_date=None,
        )
        if product == "overseas_futures":
            from .futures_pnl import unavailable_account_pnl

            account_result = unavailable_account_pnl()

        personal_metrics = None
        tracker = self._workflow_position_tracker
        if (tracker is not None and getattr(tracker, "product", None) == product
                and getattr(tracker, "provider", None) == provider
                and getattr(tracker, "broker_node_id", None) == broker_node_id):
            try:
                cache_key = (id(tracker), tracker.product, tracker.provider,
                             tracker.trading_mode, getattr(tracker, "fill_revision", 0))
                cache = self._personal_metrics_cache
                if cache is not None and cache[0] == cache_key and time.monotonic() - cache[1] < 10:
                    personal_metrics = cache[2]
                else:
                    personal_metrics = _honest_execution_count(
                        tracker.personal_metrics(), product, self.order_lifecycle_handler)
                    self._personal_metrics_cache = (cache_key, time.monotonic(), personal_metrics)
            except Exception:
                self._personal_metrics_cache = None
                logger.warning("Personal workflow ledger metrics unavailable")
        
        for listener in self._listeners:
            try:
                if not hasattr(listener, 'on_workflow_pnl_update'):
                    continue
                
                listener_start_date = getattr(listener, 'pnl_start_date', None)
                
                event_data = {
                    "job_id": self.job_id,
                    "broker_node_id": broker_node_id,
                    "product": product,
                    "paper_trading": getattr(self, '_workflow_paper_trading', False),
                    "timestamp": now,
                    
                    "workflow_pnl_rate": base_workflow_result.get("workflow_pnl_rate", 0.0),
                    "workflow_rate_unavailable_reason": base_workflow_result.get(
                        "workflow_rate_unavailable_reason"
                    ),
                    "workflow_eval_amount": base_workflow_result.get("workflow_eval_amount", 0.0),
                    "workflow_buy_amount": base_workflow_result.get("workflow_buy_amount", 0.0),
                    "workflow_pnl_amount": base_workflow_result.get("workflow_pnl_amount", 0.0),
                    
                    "other_pnl_rate": base_workflow_result.get("other_pnl_rate", 0.0),
                    "other_eval_amount": base_workflow_result.get("other_eval_amount", 0.0),
                    "other_buy_amount": base_workflow_result.get("other_buy_amount", 0.0),
                    "other_pnl_amount": base_workflow_result.get("other_pnl_amount", 0.0),
                    "total_pnl_rate": base_workflow_result.get("total_pnl_rate", 0.0),
                    "total_eval_amount": base_workflow_result.get("total_eval_amount", 0.0),
                    "total_buy_amount": base_workflow_result.get("total_buy_amount", 0.0),
                    "total_pnl_amount": base_workflow_result.get("total_pnl_amount", 0.0),
                    
                    "workflow_positions": base_workflow_result.get("workflow_positions", []),
                    "other_positions": base_workflow_result.get("other_positions", []),
                    "trust_score": base_workflow_result.get("trust_score", 0),
                    "anomaly_count": base_workflow_result.get("anomaly_count", 0),
                    "currency": currency,
                    "personal_metrics": personal_metrics,
                    "account_valuation": account_valuation,
                    "workflow_valuation": workflow_valuation,
                    "account_snapshot": deepcopy(account_snapshot) if product == "overseas_futures" else None,
                    "account_daily_snapshots": deepcopy(account_daily_snapshots) if product == "overseas_futures" else None,
                    "symbol_usage": self.symbol_budget.usage() or None,
                    
                    "workflow_overseas_stock_pnl_rate": base_workflow_result.get("workflow_overseas_stock_pnl_rate"),
                    "workflow_overseas_stock_pnl_amount": base_workflow_result.get("workflow_overseas_stock_pnl_amount"),
                    "workflow_overseas_futures_pnl_rate": base_workflow_result.get("workflow_overseas_futures_pnl_rate"),
                    "workflow_overseas_futures_pnl_amount": base_workflow_result.get("workflow_overseas_futures_pnl_amount"),
                    "workflow_korea_stock_pnl_rate": base_workflow_result.get("workflow_korea_stock_pnl_rate"),
                    "workflow_korea_stock_pnl_amount": base_workflow_result.get("workflow_korea_stock_pnl_amount"),

                    "account_total_pnl_rate": account_result.get("account_total_pnl_rate"),
                    "account_total_pnl_amount": account_result.get("account_total_pnl_amount"),
                    "account_total_eval_amount": account_result.get("account_total_eval_amount"),
                    "account_total_buy_amount": account_result.get("account_total_buy_amount"),
                    "account_overseas_stock_pnl_rate": account_result.get("account_overseas_stock_pnl_rate"),
                    "account_overseas_stock_pnl_amount": account_result.get("account_overseas_stock_pnl_amount"),
                    "account_overseas_futures_pnl_rate": account_result.get("account_overseas_futures_pnl_rate"),
                    "account_overseas_futures_pnl_amount": account_result.get("account_overseas_futures_pnl_amount"),
                    "account_korea_stock_pnl_rate": account_result.get("account_korea_stock_pnl_rate"),
                    "account_korea_stock_pnl_amount": account_result.get("account_korea_stock_pnl_amount"),

                    "total_position_count": len(account_positions) if account_positions else 0,
                    
                    "workflow_start_datetime": workflow_start,
                    "workflow_elapsed_days": elapsed_days,
                }
                
                if listener_start_date:
                    competition_workflow = self._calculate_workflow_pnl(
                        current_prices=current_prices,
                        all_positions=account_positions,
                        product=product,
                        start_date=listener_start_date,
                    )
                    competition_account = self._calculate_account_pnl(
                        account_positions=account_positions,
                        start_date=listener_start_date,
                    )
                    if product == "overseas_futures":
                        competition_account = unavailable_account_pnl()
                    
                    event_data.update({
                        "competition_start_date": listener_start_date,
                        "competition_workflow_pnl_rate": competition_workflow.get("workflow_pnl_rate"),
                        "competition_workflow_pnl_amount": competition_workflow.get("workflow_pnl_amount"),
                        "competition_workflow_overseas_stock_pnl_rate": competition_workflow.get("workflow_overseas_stock_pnl_rate"),
                        "competition_workflow_overseas_stock_pnl_amount": competition_workflow.get("workflow_overseas_stock_pnl_amount"),
                        "competition_workflow_overseas_futures_pnl_rate": competition_workflow.get("workflow_overseas_futures_pnl_rate"),
                        "competition_workflow_overseas_futures_pnl_amount": competition_workflow.get("workflow_overseas_futures_pnl_amount"),
                        "competition_workflow_korea_stock_pnl_rate": competition_workflow.get("workflow_korea_stock_pnl_rate"),
                        "competition_workflow_korea_stock_pnl_amount": competition_workflow.get("workflow_korea_stock_pnl_amount"),
                        "competition_account_pnl_rate": competition_account.get("account_total_pnl_rate"),
                        "competition_account_pnl_amount": competition_account.get("account_total_pnl_amount"),
                        "competition_account_overseas_stock_pnl_rate": competition_account.get("account_overseas_stock_pnl_rate"),
                        "competition_account_overseas_stock_pnl_amount": competition_account.get("account_overseas_stock_pnl_amount"),
                        "competition_account_overseas_futures_pnl_rate": competition_account.get("account_overseas_futures_pnl_rate"),
                        "competition_account_overseas_futures_pnl_amount": competition_account.get("account_overseas_futures_pnl_amount"),
                        "competition_account_korea_stock_pnl_rate": competition_account.get("account_korea_stock_pnl_rate"),
                        "competition_account_korea_stock_pnl_amount": competition_account.get("account_korea_stock_pnl_amount"),
                    })
                
                if product == "overseas_futures":
                    from .futures_pnl import futures_pnl_metadata

                    event_data.update(futures_pnl_metadata(account_positions))
                event = WorkflowPnLEvent(**event_data)
                await listener.on_workflow_pnl_update(event)
                
            except Exception as e:
                logger.warning(f"Listener error on_workflow_pnl_update: {e}")
        
        wf_rate = base_workflow_result.get("workflow_pnl_rate", 0.0)
        logger.debug("notify_workflow_pnl: %s (%s) workflow_rate=%s", broker_node_id, product, wf_rate)

    def _calculate_workflow_pnl(
        self,
        current_prices: Dict[str, float],
        all_positions: Optional[Dict[str, Any]],
        product: str = "overseas_stock",
        start_date: Optional[str] = None,
    ) -> Dict[str, Any]:
        if product == "overseas_futures":
            from .futures_pnl import unavailable_workflow_pnl

            return unavailable_workflow_pnl()

        if product == "korea_stock":
            from math import isfinite
            from decimal import Decimal
            reason = "price_unreported" if all_positions is None else None
            for position in (all_positions or {}).values():
                for field in ("quantity", "buy_price", "current_price"):
                    value = position.get(field)
                    if (isinstance(value, bool) or not isinstance(value, (int, float, Decimal))
                            or not isfinite(value) or value <= 0):
                        reason = "price_unreported" if field == "current_price" else "basis_unreported"
            if reason:
                return dict.fromkeys(
                    f"{scope}_{metric}" for scope in ("workflow", "other", "total")
                    for metric in ("pnl_rate", "pnl_amount", "eval_amount", "buy_amount")
                ) | {"workflow_rate_unavailable_reason": reason,
                     "workflow_positions": [], "other_positions": [],
                     "trust_score": 0, "anomaly_count": 0}

        if self._workflow_position_tracker is None:
            total_eval = 0.0
            total_buy = 0.0
            total_pnl = 0.0
            other_positions_list = []

            if all_positions:
                for symbol, pos in all_positions.items():
                    qty = pos.get("quantity", 0)
                    buy_price = pos.get("buy_price", 0)
                    current_price = pos.get("current_price", 0)
                    pnl_rate = pos.get("pnl_rate", 0)

                    eval_amt = qty * current_price
                    buy_amt = qty * buy_price
                    pnl_amount_raw = pos.get("pnl_amount")
                    if pnl_amount_raw:
                        try:
                            pnl_amt = float(pnl_amount_raw)
                        except (TypeError, ValueError):
                            pnl_amt = eval_amt - buy_amt
                    else:
                        pnl_amt = eval_amt - buy_amt

                    total_eval += eval_amt
                    total_buy += buy_amt
                    total_pnl += pnl_amt

                    other_positions_list.append(PositionDetail(
                        symbol=symbol,
                        exchange=pos.get("exchange", ""),
                        quantity=qty,
                        avg_price=buy_price,
                        current_price=current_price,
                        pnl_amount=pnl_amt,
                        pnl_rate=pnl_rate,
                    ))

            total_pnl_rate = ((total_eval - total_buy) / total_buy * 100) if total_buy > 0 else 0.0
            
            return {
                "workflow_pnl_rate": None,
                "workflow_rate_unavailable_reason": "no_tracker",
                "workflow_eval_amount": 0.0,
                "workflow_buy_amount": 0.0,
                "workflow_pnl_amount": 0.0,
                "other_pnl_rate": total_pnl_rate,
                "other_eval_amount": total_eval,
                "other_buy_amount": total_buy,
                "other_pnl_amount": total_pnl,
                "total_pnl_rate": total_pnl_rate,
                "total_eval_amount": total_eval,
                "total_buy_amount": total_buy,
                "total_pnl_amount": total_pnl,
                "workflow_positions": [],
                "other_positions": other_positions_list,
                "trust_score": 0,
                "anomaly_count": 0,
                "workflow_overseas_stock_pnl_rate": None,
                "workflow_overseas_stock_pnl_amount": None,
                "workflow_overseas_futures_pnl_rate": None,
                "workflow_overseas_futures_pnl_amount": None,
                "workflow_korea_stock_pnl_rate": None,
                "workflow_korea_stock_pnl_amount": None,
            }
        
        try:
            return self._workflow_position_tracker.calculate_pnl(
                current_prices=current_prices,
                all_positions=all_positions or {},
                start_date=start_date,
            )
        except Exception as e:
            logger.exception("calculate_workflow_pnl failed: %s", e)
            return {
                "workflow_pnl_rate": None,
                "workflow_rate_unavailable_reason": "computation_failed",
                "workflow_eval_amount": 0.0,
                "workflow_buy_amount": 0.0,
                "workflow_pnl_amount": 0.0,
                "other_pnl_rate": None,
                "other_eval_amount": 0.0,
                "other_buy_amount": 0.0,
                "other_pnl_amount": 0.0,
                "total_pnl_rate": None,
                "total_eval_amount": 0.0,
                "total_buy_amount": 0.0,
                "total_pnl_amount": 0.0,
                "workflow_positions": [],
                "other_positions": [],
                "trust_score": 0,
                "anomaly_count": 0,
            }

    def _calculate_account_pnl(
        self,
        account_positions: Optional[Dict[str, Any]],
        start_date: Optional[str] = None,
    ) -> Dict[str, Any]:
        if not account_positions:
            return {}

        for position in account_positions.values():
            if position.get("product") == "korea_stock":
                from math import isfinite
                from decimal import Decimal
                for field in ("quantity", "buy_price", "current_price", "pnl_amount"):
                    value = position.get(field)
                    if (isinstance(value, bool) or not isinstance(value, (int, float, Decimal))
                            or not isfinite(value) or (field != "pnl_amount" and value <= 0)):
                        return {}

        if any(pos.get("product") == "overseas_futures" for pos in account_positions.values()):
            from .futures_pnl import unavailable_account_pnl

            return unavailable_account_pnl()
        
        overseas_stock_positions = {}
        overseas_futures_positions = {}
        korea_stock_positions = {}

        for symbol, pos in account_positions.items():
            pos_product = pos.get("product", "overseas_stock")
            if pos_product == "overseas_stock":
                overseas_stock_positions[symbol] = pos
            elif pos_product == "overseas_futures":
                overseas_futures_positions[symbol] = pos
            elif pos_product == "korea_stock":
                korea_stock_positions[symbol] = pos

        def calc_pnl(positions: Dict[str, Any]) -> Dict[str, float]:
            total_eval = 0.0
            total_buy = 0.0
            total_pnl = 0.0
            for pos in positions.values():
                qty = pos.get("quantity", 0) or pos.get("qty", 0)
                buy_price = pos.get("buy_price", 0) or pos.get("avg_price", 0)
                current_price = pos.get("current_price", buy_price)
                eval_amt = qty * current_price
                buy_amt = qty * buy_price
                total_eval += eval_amt
                total_buy += buy_amt
                pnl_amount_raw = pos.get("pnl_amount")
                if pnl_amount_raw or (pos.get("product") == "korea_stock" and pnl_amount_raw == 0):
                    try:
                        total_pnl += float(pnl_amount_raw)
                    except (TypeError, ValueError):
                        total_pnl += eval_amt - buy_amt
                else:
                    total_pnl += eval_amt - buy_amt
            pnl_rate = ((total_eval - total_buy) / total_buy * 100) if total_buy > 0 else 0.0
            return {
                "eval": total_eval,
                "buy": total_buy,
                "pnl_amount": total_pnl,
                "pnl_rate": pnl_rate,
            }

        os_result = calc_pnl(overseas_stock_positions)
        of_result = calc_pnl(overseas_futures_positions)
        ks_result = calc_pnl(korea_stock_positions)

        total_eval = os_result["eval"] + of_result["eval"] + ks_result["eval"]
        total_buy = os_result["buy"] + of_result["buy"] + ks_result["buy"]
        total_pnl = os_result["pnl_amount"] + of_result["pnl_amount"] + ks_result["pnl_amount"]
        total_pnl_rate = ((total_eval - total_buy) / total_buy * 100) if total_buy > 0 else 0.0

        return {
            "account_total_pnl_rate": total_pnl_rate,
            "account_total_pnl_amount": total_pnl,
            "account_total_eval_amount": total_eval,
            "account_total_buy_amount": total_buy,
            "account_overseas_stock_pnl_rate": os_result["pnl_rate"],
            "account_overseas_stock_pnl_amount": os_result["pnl_amount"],
            "account_overseas_futures_pnl_rate": of_result["pnl_rate"],
            "account_overseas_futures_pnl_amount": of_result["pnl_amount"],
            "account_korea_stock_pnl_rate": ks_result["pnl_rate"],
            "account_korea_stock_pnl_amount": ks_result["pnl_amount"],
        }

    def init_workflow_position_tracker(
        self,
        broker_node_id: str,
        product: str = "overseas_stock",
        provider: str = "ls",
        paper_trading: bool = False,
    ) -> None:
        has_workflow_listener = any(
            hasattr(listener, 'on_workflow_pnl_update')
            and callable(getattr(listener, 'on_workflow_pnl_update', None))
            for listener in self._listeners
        )

        if not has_workflow_listener and self.execution_key is None:
            logger.debug("No workflow_pnl listener registered, skipping tracker init")
            return


        if self._workflow_position_tracker is not None:
            logger.debug("Workflow position tracker already initialized")
            return

        try:
            from programgarden.database import WorkflowPositionTracker

            trading_mode = "paper" if paper_trading else "live"

            db_filename = self.engine_db_filename
            db_path = self._resolve_db_path(db_filename)

            self._workflow_position_tracker = WorkflowPositionTracker(
                db_path=db_path,
                execution_key=self.execution_key,
                job_id=self.job_id,
                broker_node_id=broker_node_id,
                product=product,
                provider=provider,
                trading_mode=trading_mode,
            )

            self._workflow_position_tracker.update_trading_mode(trading_mode)

            self._workflow_position_tracker.set_fill_classified_callback(
                self._on_tracker_fill_classified
            )

            self._workflow_broker_node_id = broker_node_id
            self._workflow_product = product
            self._workflow_provider = provider
            self._workflow_paper_trading = paper_trading

            identifier = f"{product}/{provider}"
            logger.debug(f"Workflow position tracker initialized: {db_path} ({identifier}, trading_mode={trading_mode})")

        except Exception as e:
            logger.warning(f"Failed to init workflow position tracker: {e}")
            self._workflow_position_tracker = None
            if self.execution_key is not None:
                raise RuntimeError("Execution storage could not be verified") from e


    @property
    def risk_tracker(self) -> Optional[Any]:
        return self._workflow_risk_tracker

    def init_risk_tracker(
        self,
        features: set,
        product: str,
        provider: str,
        paper_trading: bool,
        account_tracking: Optional[bool] = None,
    ) -> None:
        if not features:
            return
        if self._workflow_risk_tracker is not None:
            return

        try:
            from programgarden.database import WorkflowRiskTracker

            trading_mode = "paper" if paper_trading else "live"

            db_filename = self.engine_db_filename
            db_path = self._resolve_db_path(db_filename)

            self._workflow_risk_tracker = WorkflowRiskTracker(
                db_path=db_path,
                job_id=self.job_id,
                product=product,
                provider=provider,
                trading_mode=trading_mode,
                features=features,
            )

            if "hwm" in features and (self._workflow_risk_tracker.has_hwm_data()
                                      or self._has_workflow_lots()):
                if self._workflow_position_tracker and account_tracking is not False:
                    results = self._workflow_risk_tracker.validate_hwm_on_restart(
                        self._workflow_position_tracker,
                        self._startup_account_long_quantities(product),
                        account_basis=True,
                    )
                elif self._workflow_position_tracker:
                    results = self._workflow_risk_tracker.validate_hwm_on_restart(
                        self._workflow_position_tracker)
                else:
                    results = []
                for r in results:
                    if r.action != "kept" and "events" in features:
                        self._workflow_risk_tracker.record_risk_event(
                            event_type=f"hwm_{r.action}",
                            severity="info",
                            symbol=r.symbol,
                            details={
                                "reason": r.reason,
                                "old_hwm": str(r.old_hwm) if r.old_hwm else None,
                                "new_hwm": str(r.new_hwm) if r.new_hwm else None,
                            },
                        )

            if self._workflow_position_tracker is None or account_tracking is False:
                self._workflow_risk_tracker.confirm_loaded_highs()

            self._workflow_risk_tracker.start_flush_loop()

            logger.debug(
                f"Risk tracker initialized: features={features}, "
                f"product={product}, trading_mode={trading_mode}"
            )

        except Exception as e:
            logger.warning(f"Failed to init risk tracker: {e}")
            self._workflow_risk_tracker = None

    def _has_workflow_lots(self) -> bool:
        try:
            return bool(self._workflow_position_tracker
                        and self._workflow_position_tracker.get_workflow_positions())
        except Exception:
            return False

    def has_workflow_order_ledger(self) -> bool:
        return self._workflow_position_tracker is not None

    def record_workflow_order(
        self,
        order_no: str,
        order_date: str,
        symbol: str,
        exchange: str,
        side: str,
        quantity: int,
        price: float,
        node_id: str,
        *,
        register_risk: bool = True,
        price_type: Optional[str] = None,
    ) -> None:
        if self._workflow_position_tracker is None:
            logger.debug(
                "Workflow order ledger unavailable; not recording order %s (%s %s %s)",
                order_no, symbol, side, quantity,
            )
            return
        
        try:
            self._workflow_position_tracker.record_order(
                order_no=order_no,
                order_date=order_date,
                symbol=symbol,
                exchange=exchange,
                side=side,
                quantity=quantity,
                price=price,
                job_id=self.job_id,
                node_id=node_id,
                price_type=price_type,
            )
            logger.debug(f"Recorded workflow order: {order_no} ({symbol} {side} {quantity})")

            if register_risk and self._workflow_risk_tracker:
                if side == "buy":
                    self._drop_closed_position_high(symbol)
                    if self._account_position_state(symbol)[0] != "short":
                        self._workflow_risk_tracker.register_symbol(
                            symbol=symbol,
                            exchange=exchange,
                            entry_price=price,
                            qty=quantity,
                            order_no=order_no,
                        )
                elif side == "sell":
                    remaining = self._account_long_quantity(symbol)
                    if remaining is None:
                        positions = self._workflow_position_tracker.get_workflow_positions()
                        pos = positions.get(symbol) if isinstance(positions, dict) else None
                        remaining = getattr(pos, 'quantity', 0) if pos else 0
                    if remaining <= 0 and not self._workflow_risk_tracker.is_fresh_own_buy(symbol):
                        self._workflow_risk_tracker.unregister_symbol(symbol)
        except Exception as e:
            logger.warning(f"Failed to record workflow order: {e}")

    def _drop_closed_position_high(self, symbol: str) -> None:
        risk = self._workflow_risk_tracker
        hwm = risk.get_hwm(symbol) if risk is not None else None
        if hwm is None or self._workflow_position_tracker is None:
            return
        try:
            positions = self._workflow_position_tracker.get_workflow_positions()
        except Exception:
            return
        product = self._risk_product()
        want = self._norm_symbol(symbol, product)
        for key, pos in (positions.items() if isinstance(positions, dict) else ()):
            if self._norm_symbol(key, product) == want and (getattr(pos, "quantity", 0) or 0) > 0:
                return
        if getattr(hwm, "origin", "own_order") == "account" and self._account_position_state(symbol)[0] == "long":
            return
        risk.unregister_symbol(symbol)
        risk.delete_hwm_from_db(symbol)
        logger.info("HWM of a closed position dropped at re-entry: %s", symbol)

    @staticmethod
    def _norm_symbol(symbol: Any, product: "Optional[str]") -> str:
        from .database.position_reconciliation import normalized_symbol
        try:
            return normalized_symbol(str(symbol), product or "")
        except Exception:
            return str(symbol or "").strip().upper()

    def _risk_product(self) -> "Optional[str]":
        for tracker in (self._workflow_risk_tracker, self._workflow_position_tracker):
            product = getattr(tracker, "product", None)
            if product:
                return product
        return None

    def _account_position_state(self, symbol: str) -> "tuple":
        job = self._workflow_job
        find = getattr(job, "_find_account_tracker_entry", None)
        if find is None:
            return ("unknown", None)
        try:
            try:
                entry = find(product=self._risk_product())
            except TypeError:
                entry = find()
            positions = getattr((entry or {}).get("tracker"), "_positions", None)
        except Exception:
            return ("unknown", None)
        if not isinstance(positions, dict) or not positions:
            return ("unknown", None)
        product = self._risk_product()
        want = self._norm_symbol(symbol, product)
        position = positions.get(symbol)
        if position is None:
            position = next((v for k, v in positions.items() if self._norm_symbol(k, product) == want), None)
        if position is None:
            return ("none", 0.0)
        try:
            qty = abs(float(getattr(position, "quantity", 0) or 0))
        except (TypeError, ValueError):
            return ("unknown", None)
        if qty <= 0:
            return ("none", 0.0)
        return ("short", qty) if getattr(position, "is_long", True) is False else ("long", qty)

    def _account_long_quantity(self, symbol: str) -> "Optional[float]":
        state, qty = self._account_position_state(symbol)
        if state == "unknown":
            return None
        return qty if state == "long" else 0.0

    def _startup_account_long_quantities(self, product: str) -> "Optional[Dict[str, Any]]":
        snapshot = getattr(self._startup_broker_snapshot, "positions", None)
        if snapshot is None or getattr(snapshot, "product", None) != product \
                or getattr(snapshot, "positions_complete", False) is not True:
            return None
        observed = getattr(snapshot, "observed_at", None)
        try:
            from datetime import timezone
            if (datetime.now(timezone.utc) - observed).total_seconds() > 300:
                return None
            return dict(snapshot.quantities)
        except Exception:
            return None

    @staticmethod
    def _account_longs_from_positions(product: str, positions: Dict[str, Any]) -> "Optional[Dict[str, tuple]]":
        from decimal import Decimal

        def dec(value):
            try:
                d = Decimal(str(value))
            except Exception:
                return None
            return d if d.is_finite() and d > 0 else None

        longs: Dict[str, tuple] = {}
        for symbol, position in (positions or {}).items():
            try:
                raw = Decimal(str(getattr(position, "quantity", 0) or 0))
            except Exception:
                return None
            if not raw.is_finite():
                return None
            qty = dec(abs(raw))
            if qty is None or getattr(position, "is_long", True) is False:
                continue
            if product == "korea_stock":
                amount = dec(getattr(position, "buy_amount", None))
                average = (amount / qty) if amount is not None else dec(getattr(position, "buy_price", None))
            elif product == "overseas_futures":
                average = dec(getattr(position, "entry_price", None))
            else:
                average = dec(getattr(position, "buy_price", None))
            exchange = (getattr(position, "market_code", None) or getattr(position, "market", None)
                        or getattr(position, "exchange", None) or "")
            longs[str(symbol).strip()] = (qty, average, dec(getattr(position, "current_price", None)),
                                          str(exchange))
        return longs

    def sync_hwm_with_account(self, product: str, positions: Dict[str, Any], read_id: Any = None,
                              complete: bool = True) -> None:
        risk = self._workflow_risk_tracker
        if risk is None or not risk.has_feature("hwm") or product != risk.product:
            return
        longs = self._account_longs_from_positions(product, positions)
        if longs is None:
            return
        try:
            results = risk.sync_with_account(longs, read_id=read_id, complete=complete,
                                             own_symbols=self._own_lot_symbols)
        except Exception as e:
            logger.warning("Account HWM sync failed: %s", type(e).__name__)
            return
        if results and risk.has_feature("events"):
            for r in results:
                risk.record_risk_event(
                    event_type=f"hwm_{r.action}", severity="info", symbol=r.symbol,
                    details={"reason": r.reason, "old_hwm": str(r.old_hwm) if r.old_hwm else None,
                             "new_hwm": str(r.new_hwm) if r.new_hwm else None, "basis": "account"},
                )

    def _own_lot_symbols(self) -> set:
        product = self._risk_product()
        try:
            lots = self._workflow_position_tracker.get_workflow_positions() if self._workflow_position_tracker else {}
        except Exception:
            lots = {}
        return {self._norm_symbol(s, product) for s in (lots or {})}

    def bought_by_this_automation(self, symbol: str) -> bool:
        product = self._risk_product()
        want = self._norm_symbol(symbol, product)
        risk = self._workflow_risk_tracker
        if risk is not None and want in risk.own_buy_symbols():
            return True
        try:
            lots = self._workflow_position_tracker.get_workflow_positions() if self._workflow_position_tracker else {}
        except Exception:
            lots = {}
        return any(self._norm_symbol(s, product) == want for s in (lots or {}))

    def find_workflow_order(
        self,
        order_no: str,
        order_date: Optional[str] = None,
        *,
        symbol: Optional[str] = None,
    ) -> Optional[Dict[str, Any]]:
        tracker = self._workflow_position_tracker
        if tracker is None:
            return None

        def _norm(value: Any) -> Optional[str]:
            text = str(value).strip() if value is not None else ""
            if not text:
                return None
            return (text.lstrip("0") or None) if text.isdigit() else text

        def _window(date: Any) -> List[str]:
            try:
                base = datetime.strptime(str(date or "").strip(), "%Y%m%d")
            except (TypeError, ValueError):
                return []
            return [
                (base - timedelta(days=1)).strftime("%Y%m%d"),
                (base + timedelta(days=1)).strftime("%Y%m%d"),
            ]

        def _symbol_matches(row_symbol: Any) -> bool:
            return (str(row_symbol or "").strip().upper()
                    == str(symbol or "").strip().upper())

        wanted = _norm(order_no)
        if wanted is None:
            return None

        want_symbol = bool(str(symbol or "").strip())

        import sqlite3

        columns = ("order_no, order_date, symbol, exchange, side, "
                   "quantity, price, node_id, job_id")

        def _matching_rows(scope: Tuple[Any, ...], db_path: str,
                           date: Optional[str]) -> list:
            sql = (f"SELECT {columns} FROM workflow_orders "
                   "WHERE product = ? AND provider = ? AND trading_mode = ?")
            params: Tuple[Any, ...] = scope
            if date:
                sql += " AND order_date = ?"
                params = scope + (date,)
            sql += " ORDER BY created_at DESC"
            with sqlite3.connect(db_path) as conn:
                return [r for r in conn.execute(sql, params).fetchall()
                        if _norm(r[0]) == wanted]

        try:
            scope = (tracker.product, tracker.provider, tracker.trading_mode)
            db_path = tracker.db_path

            def _rows(date: Optional[str]) -> list:
                return _matching_rows(scope, db_path, date)

            row = None
            if order_date:
                same_date = _rows(order_date)
                if same_date:
                    row = same_date[0]
                else:
                    widened = [r for d in _window(order_date) for r in _rows(d)]
                    if want_symbol:
                        widened = [r for r in widened if _symbol_matches(r[2])]
                    if len(widened) != 1:
                        return None
                    row = widened[0]
                    logger.warning(
                        "find_workflow_order: order %s recorded on %s but looked up "
                        "for %s; using the single D±1 match (symbol=%s)",
                        order_no, row[1], order_date, row[2],
                    )
            else:
                anywhere = _rows(None)
                if not anywhere:
                    return None
                row = anywhere[0]
        except Exception as e:
            logger.warning(f"find_workflow_order failed: {e}")
            return None

        return {
            "order_no": row[0],
            "order_date": row[1],
            "symbol": row[2],
            "exchange": row[3],
            "side": row[4],
            "quantity": row[5],
            "price": row[6],
            "node_id": row[7],
            "job_id": row[8],
        }

    def update_workflow_order_fill_price(
        self,
        order_no: str,
        order_date: str,
        fill_price: float,
    ) -> bool:
        if self._workflow_position_tracker is None:
            return False
        
        try:
            return self._workflow_position_tracker.update_order_fill_price(
                order_no=order_no,
                order_date=order_date,
                fill_price=fill_price,
            )
        except Exception as e:
            logger.warning(f"Failed to update order fill price: {e}")
            return False

    async def _annotate_workflow_fill_currency(self, *, currency: str, **fill_kwargs: Any) -> bool:
        tracker = self._workflow_position_tracker
        if tracker is None:
            return False
        fill_kwargs["fill_time"] = fill_kwargs.get("fill_time") or UNKNOWN_FILL_TIME
        try:
            return await tracker.annotate_fill_currency(currency=currency, **fill_kwargs)
        except ValueError:
            logger.warning("Cannot attach currency evidence to the retained execution")
            return False

    async def record_workflow_fill(
        self,
        order_no: str,
        order_date: str,
        symbol: str,
        exchange: str,
        side: str,
        quantity: int,
        price: float,
        fill_time: str,
        commda_code: str = "",
        *,
        execution_id: Optional[str | int] = None,
        account_avg_price: Optional[float] = None,
        currency: Optional[str] = None,
    ) -> str:
        if self._workflow_position_tracker is None:
            logger.debug("Workflow position tracker not initialized, skipping record_fill")
            return "skipped"
        
        ledger_fill_time = fill_time if str(fill_time or "").strip() else UNKNOWN_FILL_TIME

        try:
            from programgarden.database.workflow_position_tracker import (
                ExecutionIdentityConflictError,
                ExecutionIdentityError,
            )

            base_kwargs: Dict[str, Any] = dict(
                order_no=order_no,
                order_date=order_date,
                symbol=symbol,
                exchange=exchange,
                side=side,
                quantity=quantity,
                price=price,
                fill_time=ledger_fill_time,
                commda_code=commda_code,
            )
            if account_avg_price is not None:
                base_kwargs["account_avg_price"] = account_avg_price
            if currency is not None:
                base_kwargs["currency"] = currency

            try:
                result = await self._workflow_position_tracker.record_fill(
                    **base_kwargs,
                    **({"execution_id": execution_id} if execution_id is not None else {}),
                )
            except ExecutionIdentityConflictError:
                raise
            except ExecutionIdentityError as identity_err:
                if execution_id is None:
                    raise
                logger.warning(
                    "Execution identity unusable for fill %s/%s (execution_id=%r): %s "
                    "— retrying without it (duplicate protection dropped, fill preserved)",
                    order_date, order_no, execution_id, identity_err,
                )
                result = await self._workflow_position_tracker.record_fill(**base_kwargs)
            logger.debug(f"Recorded workflow fill: {order_no} ({symbol} {side} {quantity}@{price}) → {result}")

            if result == "workflow" and self._workflow_broker_node_id:
                try:
                    current_prices = {symbol: price}
                    currency = (
                        None if self._workflow_product == "overseas_futures" else
                        "KRW" if self._workflow_product == "korea_stock" else "USD"
                    )
                    await self.notify_workflow_pnl(
                        broker_node_id=self._workflow_broker_node_id,
                        product=self._workflow_product,
                        provider="ls-sec.co.kr",
                        current_prices=current_prices,
                        account_positions=None,
                        currency=currency,
                    )
                    logger.debug(f"PnL refresh triggered after fill: {symbol}")
                except Exception as pnl_err:
                    logger.warning(f"Failed to trigger PnL refresh: {pnl_err}")

            return result
        except Exception as e:
            logger.warning(f"Failed to record workflow fill: {e}")
            return "error"

    async def _on_tracker_fill_classified(self, fill, classification: str) -> None:
        tracker = self._workflow_position_tracker
        if tracker is None:
            return

        risk = self._workflow_risk_tracker
        if risk is not None and classification == "workflow" and getattr(fill, "side", None) == "buy":
            try:
                risk.price_own_fill(fill.order_no, fill.symbol, fill.quantity, fill.price)
            except Exception as e:
                logger.warning("HWM fill pricing failed: %s", type(e).__name__)
        elif risk is not None and classification == "workflow" and getattr(fill, "side", None) == "sell":
            try:
                risk.reduce_on_own_sell(fill.symbol, fill.quantity)
            except Exception as e:
                logger.warning("HWM sell-fill quantity update failed: %s", type(e).__name__)

        job_id = self.job_id
        node_id = None
        try:
            identity = tracker.lookup_order_identity(fill.order_no, fill.order_date)
            if identity is not None:
                row_job_id, node_id = identity
                if row_job_id:
                    job_id = row_job_id
        except Exception as e:
            logger.warning(f"Failed to resolve order identity for fill: {e}")

        received_at = getattr(fill, "received_at", None)
        received_iso = (
            received_at.isoformat() if hasattr(received_at, "isoformat")
            else datetime.now(timezone.utc).isoformat()
        )

        event = OrderFillEvent(
            job_id=job_id,
            node_id=node_id,
            order_no=fill.order_no,
            order_date=fill.order_date,
            execution_id=fill.execution_id,
            symbol=fill.symbol,
            exchange=fill.exchange,
            side=fill.side,
            quantity=fill.quantity,
            price=fill.price,
            fill_time=("" if fill.fill_time == UNKNOWN_FILL_TIME else fill.fill_time),
            product=tracker.product,
            provider=tracker.provider,
            classification=classification,
            commda_code=fill.commda_code,
            trading_mode=tracker.trading_mode,
            received_at=received_iso,
        )
        await self.notify_order_fill(event)

    async def notify_order_fill(self, event: OrderFillEvent) -> None:
        if not self._listeners:
            return

        for listener in self._listeners:
            try:
                await listener.on_order_fill(event)
            except Exception as e:
                logger.warning(f"Listener error on_order_fill: {e}")

        await asyncio.sleep(0)

    def set_workflow_order_book_date(self, order_no: str, broker_order_date: str, *,
                                     symbol: Any = None, side: Any = None, quantity: Any = None) -> bool:
        if self._workflow_position_tracker is None:
            return False
        try:
            return self._workflow_position_tracker.set_broker_order_date(
                order_no, broker_order_date, symbol=symbol, side=side, quantity=quantity)
        except Exception as e:
            logger.warning(f"Failed to stamp the broker order date: {e}")
            return False

    async def cancel_workflow_order(
        self,
        order_no: str,
        order_date: str,
    ) -> bool:
        if self._workflow_position_tracker is None:
            return False
        
        try:
            return self._workflow_position_tracker.cancel_order(order_no, order_date)
        except Exception as e:
            logger.warning(f"Failed to cancel workflow order: {e}")
            return False

    async def modify_workflow_order(
        self,
        order_no: str,
        order_date: str,
        new_quantity: Optional[int] = None,
        new_price: Optional[float] = None,
    ) -> bool:
        if self._workflow_position_tracker is None:
            return False
        
        try:
            return self._workflow_position_tracker.modify_order(
                order_no, order_date, new_quantity, new_price
            )
        except Exception as e:
            logger.warning(f"Failed to modify workflow order: {e}")
            return False

    def get_workflow_orders_without_fill_price(self) -> list:
        if self._workflow_position_tracker is None:
            return []
        
        try:
            return self._workflow_position_tracker.get_orders_without_fill_price()
        except Exception as e:
            logger.warning(f"Failed to get orders without fill price: {e}")
            return []

    def sync_workflow_fill_prices_from_history(
        self,
        fill_history: list,
    ) -> int:
        if self._workflow_position_tracker is None:
            return 0
        
        try:
            return self._workflow_position_tracker.sync_fill_prices_from_history(fill_history)
        except Exception as e:
            logger.warning(f"Failed to sync fill prices from history: {e}")
            return 0

    def sync_workflow_fills_from_history(
        self,
        fill_history: list,
    ) -> int:
        if self._workflow_position_tracker is None:
            return 0
        
        try:
            return self._workflow_position_tracker.sync_fills_from_history(fill_history)
        except Exception as e:
            logger.warning(f"Failed to sync fills from history: {e}")
            return 0

    SENSITIVE_OUTPUT_KEYS = frozenset(
        {"appkey", "appsecret", "secret", "password", "token", "api_key", "apikey", "private_key"}
    )

    def _sanitize_value(self, value: Any) -> Any:
        if isinstance(value, dict):
            return self._sanitize_outputs(value)
        if isinstance(value, (list, tuple)):
            sanitized_items = [self._sanitize_value(item) for item in value]
            return type(value)(sanitized_items) if isinstance(value, tuple) else sanitized_items
        return value

    def _sanitize_outputs(self, outputs: Optional[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
        if outputs is None:
            return None

        sanitized = {}
        for k, v in outputs.items():
            if any(sk in str(k).lower() for sk in self.SENSITIVE_OUTPUT_KEYS):
                sanitized[k] = "[REDACTED]"
            else:
                sanitized[k] = self._sanitize_value(v)

        return sanitized

    def get_all_outputs_sanitized(self, node_id: str) -> Dict[str, Any]:
        return self._sanitize_outputs(self.get_all_outputs(node_id)) or {}


    def log(
        self,
        level: str,
        message: str,
        node_id: Optional[str] = None,
        data: Optional[Dict[str, Any]] = None,
    ) -> None:
        log_entry = {
            "timestamp": datetime.utcnow().isoformat(),
            "level": level,
            "message": message,
            "node_id": node_id,
            "data": data,
        }
        self._logs.append(log_entry)
        
        if self._listeners:
            try:
                loop = asyncio.get_running_loop()
                loop.create_task(self.notify_log(level, message, node_id, data))
            except RuntimeError:
                pass

    def get_logs(
        self,
        level: Optional[str] = None,
        node_id: Optional[str] = None,
        limit: int = 100,
    ) -> List[Dict[str, Any]]:
        logs = self._logs

        if level:
            logs = [l for l in logs if l["level"] == level]
        if node_id:
            logs = [l for l in logs if l["node_id"] == node_id]

        return list(logs)[-limit:]


    def get_expression_context(self) -> ExpressionContext:
        expr_context = ExpressionContext()

        for node_id, outputs in self._outputs.items():
            for port_name, output in outputs.items():
                expr_context.set_node_output(node_id, port_name, output.value)

        if self._iteration_item is not None:
            expr_context.set_iteration_context(
                self._iteration_item,
                self._iteration_index,
                self._iteration_total,
            )

        expr_context.variables.update(self._realtime_data)

        merged_inputs = self._merge_inputs_with_defaults()
        expr_context.variables["input"] = merged_inputs

        expr_context.variables["context"] = self.context_params

        return expr_context

    def set_iteration_context(self, item: Any, index: int, total: int) -> None:
        self._iteration_item = item
        self._iteration_index = index
        self._iteration_total = total

    def clear_iteration_context(self) -> None:
        self._iteration_item = None
        self._iteration_index = 0
        self._iteration_total = 0

    def _merge_inputs_with_defaults(self) -> Dict[str, Any]:
        result = {}
        
        for name, schema in self._workflow_inputs.items():
            if isinstance(schema, dict):
                default_value = schema.get("default")
                if default_value is not None:
                    result[name] = default_value
        
        result.update(self.context_params)
        
        return result


    @property
    def resource(self):
        return self._resource_context
    
    def set_resource_context(self, resource_context) -> None:
        self._resource_context = resource_context
    
    async def check_resources_before_task(
        self,
        task_type: str = "default",
        weight: float = 1.0,
        is_order: bool = False,
        timeout: Optional[float] = 30.0,
    ) -> Dict[str, Any]:
        if self._resource_context:
            return await self._resource_context.before_task(
                task_type=task_type,
                weight=weight,
                is_order=is_order,
                timeout=timeout,
            )
        
        return {
            "can_proceed": True,
            "waited": 0.0,
            "recommended_delay": 0.0,
            "recommended_batch_size": 10,
            "throttle_level": "none",
            "reason": None,
        }
    
    async def release_resources_after_task(
        self,
        task_type: str = "default",
        weight: float = 1.0,
    ) -> None:
        if self._resource_context:
            await self._resource_context.after_task(
                task_type=task_type,
                weight=weight,
            )
    
    def get_resource_expression_context(self) -> Dict[str, Any]:
        if self._resource_context:
            return self._resource_context.get_expression_context()
        
        return {
            "recommended_batch_size": 10,
            "max_symbols": 100,
            "max_backtest_days": 1095,
            "max_workers": 4,
            "throttle_level": "none",
            "cpu_percent": 0.0,
            "memory_percent": 0.0,
            "is_healthy": True,
        }
