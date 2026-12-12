
from programgarden_community.plugins import (
    register_all_plugins,
    get_plugin,
)
from programgarden_community.nodes_registry import (
    register_all_nodes,
    get_community_node_list,
)

try:
    from importlib.metadata import version as _pkg_version

    __version__ = _pkg_version("programgarden-community")
except Exception:
    __version__ = "0.0.0+source"

register_all_plugins()
register_all_nodes()

__all__ = [
    "register_all_plugins",
    "get_plugin",
    "register_all_nodes",
    "get_community_node_list",
]
