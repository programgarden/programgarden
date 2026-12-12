
from abc import abstractmethod
from typing import List, Dict, Any, Optional, TYPE_CHECKING

from programgarden_core.nodes.base import BaseNode, InputPort, OutputPort

if TYPE_CHECKING:
    from programgarden_core.models.field_binding import FieldSchema


class BaseStorageNode(BaseNode):
    
    _inputs: List[InputPort] = [
        InputPort(
            name="trigger",
            type="signal",
            description="i18n:ports.trigger",
            required=False,
        ),
    ]
    
    _outputs: List[OutputPort] = [
        OutputPort(
            name="rows",
            type="array",
            description="i18n:ports.storage_rows",
        ),
        OutputPort(
            name="affected_count",
            type="integer",
            description="i18n:ports.storage_affected_count",
        ),
    ]
    
    @classmethod
    @abstractmethod
    def get_field_schema(cls) -> Dict[str, "FieldSchema"]:
        raise NotImplementedError
