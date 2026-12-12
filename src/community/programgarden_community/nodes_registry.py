

def register_all_nodes() -> None:
    from programgarden_core.registry import NodeTypeRegistry
    
    registry = NodeTypeRegistry()
    
    from programgarden_community.nodes.messaging import TelegramNode

    messaging_nodes = [
        TelegramNode,
    ]

    for node_class in messaging_nodes:
        try:
            registry.register_community(
                node_class,
                source="community",
                trust_level="community",
            )
        except ValueError as e:
            pass

    from programgarden_community.nodes.analysis import PerformanceReportNode

    analysis_nodes = [
        PerformanceReportNode,
    ]

    for node_class in analysis_nodes:
        try:
            registry.register_community(
                node_class,
                source="community",
                trust_level="community",
            )
        except ValueError as e:
            pass


def get_community_node_list() -> list:
    return [
        {
            "type": "TelegramNode",
            "category": "messaging",
            "description": "Send messages via Telegram Bot API",
            "requires_credential": True,
        },
        {
            "type": "PerformanceReportNode",
            "category": "analysis",
            "description": "Performance/risk report (Sharpe, Sortino, drawdown, CAGR, beta) via quantstats. Requires the 'perf' extra.",
            "requires_credential": False,
        },
    ]
