
from typing import Protocol, Optional, Dict, Any, List, Union, runtime_checkable
from enum import Enum
from dataclasses import dataclass, field
from datetime import datetime, timezone
from decimal import Decimal

from programgarden_core.models.resilience import RetryEvent


class NodeState(str, Enum):
    PENDING = "pending"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"
    SKIPPED = "skipped"
    THROTTLING = "throttling"


class EdgeState(str, Enum):
    IDLE = "idle"
    TRANSMITTING = "transmitting"
    TRANSMITTED = "transmitted"


@dataclass
class NodeStateEvent:
    job_id: str
    node_id: str
    node_type: str
    state: NodeState
    timestamp: datetime = field(default_factory=datetime.utcnow)
    outputs: Optional[Dict[str, Any]] = None
    error: Optional[str] = None
    duration_ms: Optional[float] = None
    warnings: Optional[List[str]] = None


@dataclass
class EdgeStateEvent:
    job_id: str
    from_node_id: str
    from_port: str
    to_node_id: str
    to_port: str
    state: EdgeState
    timestamp: datetime = field(default_factory=datetime.utcnow)
    data_preview: Optional[str] = None


@dataclass
class LogEvent:
    job_id: str
    level: str
    message: str
    timestamp: datetime = field(default_factory=datetime.utcnow)
    node_id: Optional[str] = None
    data: Optional[Dict[str, Any]] = None


@dataclass
class JobStateEvent:
    job_id: str
    state: str
    timestamp: datetime = field(default_factory=datetime.utcnow)
    stats: Optional[Dict[str, Any]] = None


@dataclass
class DisplayDataEvent:
    job_id: str
    node_id: str
    chart_type: str
    title: Optional[str]
    data: Any
    x_label: Optional[str] = None
    y_label: Optional[str] = None
    options: Optional[Dict[str, Any]] = None
    data_schema: Optional[Dict[str, Any]] = None
    timestamp: datetime = field(default_factory=datetime.utcnow)


@dataclass
class PositionDetail:
    symbol: str
    exchange: str
    quantity: Union[Decimal, float, int]
    avg_price: Union[Decimal, float]
    current_price: Union[Decimal, float]
    pnl_amount: Union[Decimal, float]
    pnl_rate: Union[Decimal, float]


@dataclass
class WorkflowPnLEvent:
    job_id: str
    broker_node_id: str
    product: str

    workflow_pnl_rate: Optional[Union[Decimal, float]]
    workflow_eval_amount: Optional[Union[Decimal, float]]
    workflow_buy_amount: Optional[Union[Decimal, float]]
    workflow_pnl_amount: Optional[Union[Decimal, float]]
    
    other_pnl_rate: Optional[Union[Decimal, float]]
    other_eval_amount: Optional[Union[Decimal, float]]
    other_buy_amount: Optional[Union[Decimal, float]]
    other_pnl_amount: Optional[Union[Decimal, float]]
    
    total_pnl_rate: Optional[Union[Decimal, float]]
    total_eval_amount: Optional[Union[Decimal, float]]
    total_buy_amount: Optional[Union[Decimal, float]]
    total_pnl_amount: Optional[Union[Decimal, float]]
    
    workflow_positions: list = field(default_factory=list)
    other_positions: list = field(default_factory=list)
    
    trust_score: int = 100
    anomaly_count: int = 0

    paper_trading: bool = False

    currency: Optional[str] = "USD"
    timestamp: datetime = field(default_factory=datetime.utcnow)
    
    monetary_status: Optional[str] = None
    monetary_basis: Optional[str] = None
    monetary_unavailable_reason: Optional[str] = None
    workflow_rate_unavailable_reason: Optional[str] = None
    pnl_by_currency: Dict[str, Any] = field(default_factory=dict)
    monetary_positions: Dict[str, Any] = field(default_factory=dict)
    unavailable_position_count: int = 0
    personal_metrics: Optional[Dict[str, Any]] = None


    workflow_overseas_stock_pnl_rate: Optional[Union[Decimal, float]] = None
    workflow_overseas_stock_pnl_amount: Optional[Union[Decimal, float]] = None
    workflow_overseas_futures_pnl_rate: Optional[Union[Decimal, float]] = None
    workflow_overseas_futures_pnl_amount: Optional[Union[Decimal, float]] = None
    workflow_korea_stock_pnl_rate: Optional[Union[Decimal, float]] = None
    workflow_korea_stock_pnl_amount: Optional[Union[Decimal, float]] = None

    account_total_pnl_rate: Optional[Union[Decimal, float]] = None
    account_total_pnl_amount: Optional[Union[Decimal, float]] = None
    account_total_eval_amount: Optional[Union[Decimal, float]] = None
    account_total_buy_amount: Optional[Union[Decimal, float]] = None

    total_position_count: int = 0

    account_overseas_stock_pnl_rate: Optional[Union[Decimal, float]] = None
    account_overseas_stock_pnl_amount: Optional[Union[Decimal, float]] = None
    account_overseas_futures_pnl_rate: Optional[Union[Decimal, float]] = None
    account_overseas_futures_pnl_amount: Optional[Union[Decimal, float]] = None
    account_korea_stock_pnl_rate: Optional[Union[Decimal, float]] = None
    account_korea_stock_pnl_amount: Optional[Union[Decimal, float]] = None

    workflow_start_datetime: Optional[datetime] = None
    workflow_elapsed_days: Optional[int] = None

    competition_start_date: Optional[str] = None

    competition_workflow_pnl_rate: Optional[Union[Decimal, float]] = None
    competition_workflow_pnl_amount: Optional[Union[Decimal, float]] = None
    competition_workflow_overseas_stock_pnl_rate: Optional[Union[Decimal, float]] = None
    competition_workflow_overseas_stock_pnl_amount: Optional[Union[Decimal, float]] = None
    competition_workflow_overseas_futures_pnl_rate: Optional[Union[Decimal, float]] = None
    competition_workflow_overseas_futures_pnl_amount: Optional[Union[Decimal, float]] = None
    competition_workflow_korea_stock_pnl_rate: Optional[Union[Decimal, float]] = None
    competition_workflow_korea_stock_pnl_amount: Optional[Union[Decimal, float]] = None

    competition_account_pnl_rate: Optional[Union[Decimal, float]] = None
    competition_account_pnl_amount: Optional[Union[Decimal, float]] = None
    competition_account_overseas_stock_pnl_rate: Optional[Union[Decimal, float]] = None
    competition_account_overseas_stock_pnl_amount: Optional[Union[Decimal, float]] = None
    competition_account_overseas_futures_pnl_rate: Optional[Union[Decimal, float]] = None
    competition_account_overseas_futures_pnl_amount: Optional[Union[Decimal, float]] = None
    competition_account_korea_stock_pnl_rate: Optional[Union[Decimal, float]] = None
    competition_account_korea_stock_pnl_amount: Optional[Union[Decimal, float]] = None
    account_valuation: Optional[Dict[str, Any]] = None
    workflow_valuation: Optional[Dict[str, Any]] = None
    account_snapshot: Optional[Dict[str, Any]] = None
    account_daily_snapshots: Optional[Dict[str, Any]] = None
    symbol_usage: Optional[Dict[str, Any]] = None


@dataclass
class RiskEvent:
    job_id: str
    event_type: str
    severity: str
    symbol: Optional[str] = None
    exchange: Optional[str] = None
    details: Dict[str, Any] = field(default_factory=dict)
    action_hint: str = "advisory"
    timestamp: datetime = field(default_factory=datetime.utcnow)


@dataclass
class LLMStreamEvent:
    job_id: str
    node_id: str
    token: str
    is_final: bool = False
    timestamp: datetime = field(default_factory=datetime.utcnow)


@dataclass
class TokenUsageEvent:
    job_id: str
    node_id: str
    model: str
    input_tokens: int
    output_tokens: int
    total_tokens: int
    cost_usd: float = 0.0
    accumulated_tokens: int = 0
    timestamp: datetime = field(default_factory=datetime.utcnow)


@dataclass
class AIToolCallEvent:
    job_id: str
    node_id: str
    tool_name: str
    tool_node_id: str
    tool_input: Dict[str, Any] = field(default_factory=dict)
    tool_output: Any = None
    duration_ms: Optional[float] = None
    timestamp: datetime = field(default_factory=datetime.utcnow)


class NotificationCategory(str, Enum):
    SIGNAL_TRIGGERED = "signal_triggered"
    RISK_ALERT = "risk_alert"
    RISK_HALT = "risk_halt"
    WORKFLOW_STARTED = "workflow_started"
    WORKFLOW_COMPLETED = "workflow_completed"
    WORKFLOW_FAILED = "workflow_failed"
    RETRY_EXHAUSTED = "retry_exhausted"
    SCHEDULE_STARTED = "schedule_started"
    CONNECTION_LOST = "connection_lost"
    CONNECTION_RESTORED = "connection_restored"
    CONNECTION_FAILED = "connection_failed"
    ORDER_REJECTED = "order_rejected"


class NotificationSeverity(str, Enum):
    INFO = "info"
    WARNING = "warning"
    CRITICAL = "critical"


@dataclass
class NotificationEvent:
    job_id: str
    category: NotificationCategory
    severity: NotificationSeverity
    title: str
    message: str
    node_id: Optional[str] = None
    node_type: Optional[str] = None
    data: Dict[str, Any] = field(default_factory=dict)
    timestamp: datetime = field(default_factory=datetime.utcnow)


@dataclass
class RestartEvent:
    job_id: str
    restart_reason: str
    checkpoint_age_sec: float
    workflow_type: str
    skipped_nodes: List[str] = field(default_factory=list)
    data_gap_warning: Optional[str] = None
    timestamp: datetime = field(default_factory=lambda: datetime.now(timezone.utc))


@dataclass
class OrderFillEvent:
    job_id: str
    order_no: str
    order_date: str
    symbol: str
    exchange: str
    side: str
    quantity: Union[Decimal, float, int]
    price: Union[Decimal, float]
    fill_time: str
    product: str
    provider: str
    classification: str
    commda_code: str
    trading_mode: str
    received_at: str
    node_id: Optional[str] = None
    execution_id: Optional[Union[str, int]] = None
    timestamp: datetime = field(default_factory=lambda: datetime.now(timezone.utc))


@runtime_checkable
class ExecutionListener(Protocol):
    
    async def on_node_state_change(self, event: NodeStateEvent) -> None:
        ...
    
    async def on_edge_state_change(self, event: EdgeStateEvent) -> None:
        ...
    
    async def on_log(self, event: LogEvent) -> None:
        ...
    
    async def on_job_state_change(self, event: JobStateEvent) -> None:
        ...
    
    async def on_display_data(self, event: 'DisplayDataEvent') -> None:
        ...

    async def on_workflow_pnl_update(self, event: 'WorkflowPnLEvent') -> None:
        ...

    async def on_retry(self, event: 'RetryEvent') -> None:
        ...

    async def on_llm_stream(self, event: LLMStreamEvent) -> None:
        ...

    async def on_token_usage(self, event: TokenUsageEvent) -> None:
        ...

    async def on_ai_tool_call(self, event: AIToolCallEvent) -> None:
        ...

    async def on_risk_event(self, event: 'RiskEvent') -> None:
        ...

    async def on_restart(self, event: 'RestartEvent') -> None:
        ...

    async def on_notification(self, event: 'NotificationEvent') -> None:
        ...

    async def on_order_fill(self, event: 'OrderFillEvent') -> None:
        ...


class BaseExecutionListener:
    
    def __init__(self, start_date: Optional[str] = None):
        self.pnl_start_date = start_date
    
    async def on_node_state_change(self, event: NodeStateEvent) -> None:
        pass
    
    async def on_edge_state_change(self, event: EdgeStateEvent) -> None:
        pass
    
    async def on_log(self, event: LogEvent) -> None:
        pass
    
    async def on_job_state_change(self, event: JobStateEvent) -> None:
        pass
    
    async def on_display_data(self, event: DisplayDataEvent) -> None:
        pass

    async def on_workflow_pnl_update(self, event: WorkflowPnLEvent) -> None:
        pass

    async def on_retry(self, event: 'RetryEvent') -> None:
        pass

    async def on_llm_stream(self, event: LLMStreamEvent) -> None:
        pass

    async def on_token_usage(self, event: TokenUsageEvent) -> None:
        pass

    async def on_ai_tool_call(self, event: AIToolCallEvent) -> None:
        pass

    async def on_risk_event(self, event: 'RiskEvent') -> None:
        pass

    async def on_restart(self, event: 'RestartEvent') -> None:
        pass

    async def on_notification(self, event: 'NotificationEvent') -> None:
        pass

    async def on_order_fill(self, event: 'OrderFillEvent') -> None:
        pass

    async def on_system_notice(self, code: str, message: str, data: Dict[str, Any]) -> None:
        pass


class ConsoleExecutionListener(BaseExecutionListener):
    
    def __init__(self, verbose: bool = False, start_date: Optional[str] = None):
        super().__init__(start_date=start_date)
        self.verbose = verbose
    
    async def on_node_state_change(self, event: NodeStateEvent) -> None:
        state_emoji = {
            NodeState.PENDING: "⏳",
            NodeState.RUNNING: "🔄",
            NodeState.COMPLETED: "✅",
            NodeState.FAILED: "❌",
            NodeState.SKIPPED: "⏭️",
        }
        emoji = state_emoji.get(event.state, "❓")
        
        msg = f"{emoji} [{event.node_id}] {event.state.value}"
        if event.duration_ms:
            msg += f" ({event.duration_ms:.1f}ms)"
        if event.error:
            msg += f" - {event.error}"
        
        print(msg)
    
    async def on_edge_state_change(self, event: EdgeStateEvent) -> None:
        if not self.verbose:
            return
        
        state_emoji = {
            EdgeState.IDLE: "⚪",
            EdgeState.TRANSMITTING: "🔵",
            EdgeState.TRANSMITTED: "🟢",
        }
        emoji = state_emoji.get(event.state, "❓")
        
        print(f"{emoji} {event.from_node_id}.{event.from_port} → {event.to_node_id}.{event.to_port}")
    
    async def on_log(self, event: LogEvent) -> None:
        level_color = {
            "debug": "\033[90m",
            "info": "\033[92m",
            "warning": "\033[93m",
            "error": "\033[91m",
        }
        reset = "\033[0m"
        color = level_color.get(event.level, "")
        
        node_tag = f"[{event.node_id}] " if event.node_id else ""
        print(f"{color}{event.level.upper():>7}{reset} {node_tag}{event.message}")
    
    async def on_job_state_change(self, event: JobStateEvent) -> None:
        state_emoji = {
            "pending": "⏳",
            "running": "🚀",
            "completed": "🎉",
            "failed": "💥",
            "cancelled": "🛑",
            "stopping": "🔻",
        }
        emoji = state_emoji.get(event.state, "❓")
        
        print(f"\n{emoji} Job [{event.job_id}] → {event.state}")
        if event.stats:
            print(f"   Stats: {event.stats}")

    async def on_workflow_pnl_update(self, event: WorkflowPnLEvent) -> None:
        if event.workflow_pnl_rate is None or event.total_pnl_rate is None:
            print(f"[{event.broker_node_id}] Workflow/account return unavailable "
                  f"({event.monetary_unavailable_reason or 'missing monetary evidence'})")
            return
        wf_pnl = float(event.workflow_pnl_rate)
        total_pnl = float(event.total_pnl_rate)

        wf_emoji = "📈" if wf_pnl >= 0 else "📉"
        wf_color = "\033[92m" if wf_pnl >= 0 else "\033[91m"
        reset = "\033[0m"

        trust_badge = "🟢" if event.trust_score >= 80 else "🟡" if event.trust_score >= 50 else "🔴"

        print(f"{wf_emoji} [{event.broker_node_id}] Workflow: {wf_color}{wf_pnl:+.2f}%{reset} "
              f"| Total: {total_pnl:+.2f}% | Positions: {event.total_position_count} "
              f"| Trust: {trust_badge} {event.trust_score}")

    async def on_retry(self, event: 'RetryEvent') -> None:
        from programgarden_core.models.resilience import RetryEvent as _RetryEvent

        yellow = "\033[93m"
        reset = "\033[0m"

        print(f"{yellow}⚠️  [{event.node_id}] {event.error_type.value} 발생, "
              f"재시도 중 ({event.attempt}/{event.max_retries})... "
              f"{event.next_retry_in:.1f}초 후{reset}")

    async def on_risk_event(self, event: 'RiskEvent') -> None:
        severity_style = {
            "info": ("\033[94m", "ℹ️"),
            "warning": ("\033[93m", "⚠️"),
            "critical": ("\033[91m", "🚨"),
        }
        reset = "\033[0m"
        color, emoji = severity_style.get(event.severity, ("\033[0m", "❓"))

        symbol_tag = f" [{event.symbol}]" if event.symbol else ""
        print(f"{color}{emoji} RISK {event.severity.upper()}{symbol_tag} "
              f"{event.event_type}: {event.details}{reset}")

    async def on_notification(self, event: 'NotificationEvent') -> None:
        severity_style = {
            "info": ("\033[94m", "ℹ️"),
            "warning": ("\033[93m", "⚠️"),
            "critical": ("\033[91m", "🚨"),
        }
        reset = "\033[0m"
        sev = event.severity.value if isinstance(event.severity, Enum) else event.severity
        color, emoji = severity_style.get(sev, ("\033[0m", "❓"))

        cat = event.category.value if isinstance(event.category, Enum) else event.category
        node_tag = f" [{event.node_id}]" if event.node_id else ""
        print(f"{color}{emoji} NOTIFY {cat.upper()}{node_tag} {event.title}{reset}")
        if event.message:
            print(f"   {event.message}")

    async def on_order_fill(self, event: 'OrderFillEvent') -> None:
        node_tag = f" [{event.node_id}]" if event.node_id else ""
        print(f"💵 FILL{node_tag} {event.symbol} {event.side} {event.quantity}@{event.price} "
              f"[{event.classification}] order={event.order_no} ({event.trading_mode})")
