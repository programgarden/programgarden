
import json
import hashlib
import logging
import sqlite3
from datetime import datetime, timezone
from decimal import Decimal
from typing import Any, Dict, List, Optional, Tuple

logger = logging.getLogger(__name__)

MAX_OUTPUT_SIZE = 1_048_576


class CheckpointManager:

    def __init__(self, db_path: str):
        self.db_path = db_path
        self._ensure_tables()


    def _ensure_tables(self) -> None:
        with sqlite3.connect(self.db_path) as conn:
            conn.execute("PRAGMA journal_mode=WAL")
            conn.execute("""
                CREATE TABLE IF NOT EXISTS checkpoint_meta (
                    job_id TEXT PRIMARY KEY,
                    workflow_id TEXT NOT NULL,
                    status TEXT NOT NULL,
                    workflow_type TEXT NOT NULL,
                    completed_nodes TEXT NOT NULL,
                    stats TEXT NOT NULL,
                    context_params TEXT,
                    workflow_json_hash TEXT,
                    workflow_start_datetime TEXT,
                    risk_halt INTEGER NOT NULL DEFAULT 0,
                    created_at TEXT NOT NULL
                )
            """)
            conn.execute("""
                CREATE TABLE IF NOT EXISTS checkpoint_outputs (
                    job_id TEXT NOT NULL,
                    node_id TEXT NOT NULL,
                    port_name TEXT NOT NULL,
                    value_json TEXT NOT NULL,
                    value_type TEXT NOT NULL DEFAULT 'json',
                    PRIMARY KEY (job_id, node_id, port_name)
                )
            """)
            conn.execute("""
                CREATE TABLE IF NOT EXISTS order_idempotency (
                    job_id TEXT NOT NULL,
                    idempotency_key TEXT NOT NULL,
                    order_result_json TEXT NOT NULL,
                    submitted_at TEXT NOT NULL,
                    PRIMARY KEY (job_id, idempotency_key)
                )
            """)
            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_order_idem_job_time "
                "ON order_idempotency(job_id, submitted_at)"
            )
            conn.commit()


    @staticmethod
    def _serialize_value(value: Any) -> Tuple[str, str]:
        if value is None:
            return "null", "null"
        if isinstance(value, bool):
            return json.dumps(value), "bool"
        if isinstance(value, int):
            return str(value), "int"
        if isinstance(value, float):
            return str(value), "float"
        if isinstance(value, Decimal):
            return str(value), "decimal"
        if isinstance(value, (dict, list)):
            return json.dumps(value, default=str), "json"
        return str(value), "string"

    @staticmethod
    def _deserialize_value(value_json: Optional[str], value_type: str) -> Any:
        if value_json is None or value_type == "null":
            return None
        if value_type == "bool":
            return json.loads(value_json)
        if value_type == "int":
            return int(value_json)
        if value_type == "float":
            return float(value_json)
        if value_type == "decimal":
            return Decimal(value_json)
        if value_type == "json":
            return json.loads(value_json)
        return value_json

    @staticmethod
    def compute_workflow_hash(definition: Dict[str, Any]) -> str:
        from programgarden_core import NODE_METADATA_KEYS

        nodes = [
            {k: v for k, v in n.items() if k not in NODE_METADATA_KEYS}
            if isinstance(n, dict) else n
            for n in definition.get("nodes", [])
        ]
        hashable = {
            "nodes": nodes,
            "edges": definition.get("edges", []),
        }
        raw = json.dumps(hashable, sort_keys=True, default=str)
        return hashlib.sha256(raw.encode()).hexdigest()[:16]


    def save_checkpoint(
        self,
        job_id: str,
        workflow_id: str,
        status: str,
        workflow_type: str,
        completed_nodes: List[str],
        stats: Dict[str, Any],
        node_outputs: Dict[str, Dict[str, Any]],
        workflow_json_hash: Optional[str] = None,
        workflow_start_datetime: Optional[str] = None,
        risk_halt: bool = False,
        context_params: Optional[Dict[str, Any]] = None,
    ) -> None:
        now = datetime.now(timezone.utc).isoformat()

        with sqlite3.connect(self.db_path) as conn:
            conn.execute("""
                INSERT INTO checkpoint_meta
                    (job_id, workflow_id, status, workflow_type,
                     completed_nodes, stats, context_params,
                     workflow_json_hash, workflow_start_datetime,
                     risk_halt, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(job_id) DO UPDATE SET
                    status=excluded.status,
                    workflow_type=excluded.workflow_type,
                    completed_nodes=excluded.completed_nodes,
                    stats=excluded.stats,
                    context_params=excluded.context_params,
                    workflow_json_hash=excluded.workflow_json_hash,
                    workflow_start_datetime=excluded.workflow_start_datetime,
                    risk_halt=excluded.risk_halt,
                    created_at=excluded.created_at
            """, (
                job_id, workflow_id, status, workflow_type,
                json.dumps(completed_nodes),
                json.dumps(stats, default=str),
                json.dumps(context_params, default=str) if context_params else None,
                workflow_json_hash,
                workflow_start_datetime,
                1 if risk_halt else 0,
                now,
            ))

            conn.execute(
                "DELETE FROM checkpoint_outputs WHERE job_id = ?",
                (job_id,),
            )

            for node_id, ports in node_outputs.items():
                for port_name, value in ports.items():
                    value_json, value_type = self._serialize_value(value)
                    if len(value_json) > MAX_OUTPUT_SIZE:
                        logger.warning(
                            f"Checkpoint: 대형 output 스킵 ({node_id}.{port_name}, "
                            f"{len(value_json)} bytes)"
                        )
                        continue
                    conn.execute("""
                        INSERT INTO checkpoint_outputs
                            (job_id, node_id, port_name, value_json, value_type)
                        VALUES (?, ?, ?, ?, ?)
                    """, (job_id, node_id, port_name, value_json, value_type))

            conn.commit()

        logger.debug(
            f"Checkpoint 저장: job={job_id}, "
            f"completed={len(completed_nodes)}, outputs={sum(len(p) for p in node_outputs.values())}"
        )

    def load_checkpoint(self, job_id: str) -> Optional[Dict[str, Any]]:
        with sqlite3.connect(self.db_path) as conn:
            conn.row_factory = sqlite3.Row
            row = conn.execute(
                "SELECT * FROM checkpoint_meta WHERE job_id = ?",
                (job_id,),
            ).fetchone()

            if not row:
                return None

            meta = dict(row)
            meta["completed_nodes"] = json.loads(meta["completed_nodes"])
            meta["stats"] = json.loads(meta["stats"])
            meta["risk_halt"] = bool(meta["risk_halt"])
            if meta["context_params"]:
                meta["context_params"] = json.loads(meta["context_params"])

            output_rows = conn.execute(
                "SELECT node_id, port_name, value_json, value_type "
                "FROM checkpoint_outputs WHERE job_id = ?",
                (job_id,),
            ).fetchall()

            node_outputs: Dict[str, Dict[str, Any]] = {}
            for orow in output_rows:
                nid = orow["node_id"]
                if nid not in node_outputs:
                    node_outputs[nid] = {}
                node_outputs[nid][orow["port_name"]] = self._deserialize_value(
                    orow["value_json"], orow["value_type"],
                )

            meta["node_outputs"] = node_outputs
            return meta

    def delete_checkpoint(self, job_id: str) -> None:
        with sqlite3.connect(self.db_path) as conn:
            conn.execute("DELETE FROM checkpoint_meta WHERE job_id = ?", (job_id,))
            conn.execute("DELETE FROM checkpoint_outputs WHERE job_id = ?", (job_id,))
            conn.execute("DELETE FROM order_idempotency WHERE job_id = ?", (job_id,))
            conn.commit()
        logger.debug(f"Checkpoint 삭제: job={job_id}")


    def record_order_submission(
        self,
        job_id: str,
        idempotency_key: str,
        order_result: Dict[str, Any],
    ) -> None:
        now = datetime.now(timezone.utc).isoformat()
        result_json = json.dumps(order_result, default=str)
        with sqlite3.connect(self.db_path) as conn:
            conn.execute("""
                INSERT OR IGNORE INTO order_idempotency
                    (job_id, idempotency_key, order_result_json, submitted_at)
                VALUES (?, ?, ?, ?)
            """, (job_id, idempotency_key, result_json, now))
            conn.commit()
        logger.debug(
            f"Order idempotency 기록: job={job_id}, key={idempotency_key}, "
            f"order_no={order_result.get('order_no', '?')}"
        )

    def get_submitted_order(
        self,
        job_id: str,
        idempotency_key: str,
    ) -> Optional[Dict[str, Any]]:
        with sqlite3.connect(self.db_path) as conn:
            row = conn.execute(
                "SELECT order_result_json FROM order_idempotency "
                "WHERE job_id = ? AND idempotency_key = ?",
                (job_id, idempotency_key),
            ).fetchone()
        if row is None:
            return None
        return json.loads(row[0])

    def prune_order_idempotency(self, job_id: str, keep: int = 5000) -> int:
        with sqlite3.connect(self.db_path) as conn:
            cur = conn.execute(
                """
                DELETE FROM order_idempotency
                WHERE job_id = ?
                  AND submitted_at < (
                    SELECT submitted_at FROM order_idempotency
                    WHERE job_id = ? ORDER BY submitted_at DESC
                    LIMIT 1 OFFSET ?
                  )
                """,
                (job_id, job_id, keep - 1),
            )
            conn.commit()
            return cur.rowcount

    def has_checkpoint(self, job_id: str) -> bool:
        with sqlite3.connect(self.db_path) as conn:
            row = conn.execute(
                "SELECT 1 FROM checkpoint_meta WHERE job_id = ?",
                (job_id,),
            ).fetchone()
            return row is not None

    def get_checkpoint_info(self, job_id: str) -> Optional[Dict[str, Any]]:
        with sqlite3.connect(self.db_path) as conn:
            conn.row_factory = sqlite3.Row
            row = conn.execute(
                "SELECT job_id, workflow_id, status, workflow_type, "
                "completed_nodes, stats, workflow_start_datetime, "
                "risk_halt, created_at FROM checkpoint_meta WHERE job_id = ?",
                (job_id,),
            ).fetchone()

            if not row:
                return None

            info = dict(row)
            info["completed_nodes"] = json.loads(info["completed_nodes"])
            info["stats"] = json.loads(info["stats"])
            info["risk_halt"] = bool(info["risk_halt"])
            return info
