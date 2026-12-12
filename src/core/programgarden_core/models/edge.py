
from enum import Enum
from typing import Optional
from pydantic import BaseModel, ConfigDict, Field, model_validator


class EdgeType(str, Enum):
    MAIN = "main"
    TOOL = "tool"
    AI_MODEL = "ai_model"


class Edge(BaseModel):

    model_config = ConfigDict(populate_by_name=True)

    from_node: str = Field(
        ...,
        alias="from",
        description="출발 노드 ID",
    )
    to_node: str = Field(
        ...,
        alias="to",
        description="도착 노드 ID",
    )
    from_port: Optional[str] = Field(
        default=None,
        description="출발 포트 (예: IfNode의 true/false)",
    )
    edge_type: EdgeType = Field(
        default=EdgeType.MAIN,
        alias="type",
        description="엣지 타입 (main: 실행 순서, tool: AI Tool, ai_model: LLM 연결)",
    )

    description: Optional[str] = Field(
        default=None,
        description="연결 설명",
    )

    @property
    def is_dag_edge(self) -> bool:
        return self.edge_type == EdgeType.MAIN

    @model_validator(mode='before')
    @classmethod
    def extract_node_ids(cls, values: dict) -> dict:
        if isinstance(values, dict):
            from_val = values.get('from') or values.get('from_node')
            to_val = values.get('to') or values.get('to_node')

            if from_val:
                from_str = str(from_val)
                if '.' in from_str:
                    parts = from_str.split('.', 1)
                    values['from'] = parts[0]
                    if not values.get('from_port'):
                        values['from_port'] = parts[1]
                else:
                    values['from'] = from_str
            if to_val:
                values['to'] = str(to_val).split('.')[0]

        return values

    @property
    def from_node_id(self) -> str:
        return self.from_node

    @property
    def to_node_id(self) -> str:
        return self.to_node
