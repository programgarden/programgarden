
from typing import List, Dict, Any, Optional, Tuple
import re


class SQLQueryBuilder:
    
    @staticmethod
    def validate_identifier(name: str) -> str:
        if not name:
            raise ValueError("Identifier cannot be empty")
        
        if not re.match(r'^[a-zA-Z_][a-zA-Z0-9_]*$', name):
            raise ValueError(f"Invalid identifier: {name}. Only alphanumeric and underscore allowed.")
        
        return name
    
    @staticmethod
    def build_select(
        table: str,
        columns: Optional[List[str]] = None,
        where_clause: Optional[str] = None,
    ) -> str:
        table = SQLQueryBuilder.validate_identifier(table)
        
        if columns:
            validated_cols = [SQLQueryBuilder.validate_identifier(c) for c in columns]
            cols_str = ", ".join(validated_cols)
        else:
            cols_str = "*"
        
        query = f"SELECT {cols_str} FROM {table}"
        
        if where_clause:
            query += f" WHERE {where_clause}"
        
        return query
    
    @staticmethod
    def build_insert(
        table: str,
        columns: List[str],
    ) -> str:
        table = SQLQueryBuilder.validate_identifier(table)
        validated_cols = [SQLQueryBuilder.validate_identifier(c) for c in columns]
        
        cols_str = ", ".join(validated_cols)
        placeholders = ", ".join([f":{c}" for c in validated_cols])
        
        return f"INSERT INTO {table} ({cols_str}) VALUES ({placeholders})"
    
    @staticmethod
    def build_update(
        table: str,
        columns: List[str],
        where_clause: Optional[str] = None,
    ) -> str:
        table = SQLQueryBuilder.validate_identifier(table)
        validated_cols = [SQLQueryBuilder.validate_identifier(c) for c in columns]
        
        set_clause = ", ".join([f"{c} = :{c}" for c in validated_cols])
        
        query = f"UPDATE {table} SET {set_clause}"
        
        if where_clause:
            query += f" WHERE {where_clause}"
        
        return query
    
    @staticmethod
    def build_delete(
        table: str,
        where_clause: Optional[str] = None,
    ) -> str:
        table = SQLQueryBuilder.validate_identifier(table)
        
        query = f"DELETE FROM {table}"
        
        if where_clause:
            query += f" WHERE {where_clause}"
        
        return query
    
    @staticmethod
    def build_upsert(
        table: str,
        columns: List[str],
        on_conflict: str,
    ) -> str:
        table = SQLQueryBuilder.validate_identifier(table)
        conflict_col = SQLQueryBuilder.validate_identifier(on_conflict)
        validated_cols = [SQLQueryBuilder.validate_identifier(c) for c in columns]
        
        cols_str = ", ".join(validated_cols)
        placeholders = ", ".join([f":{c}" for c in validated_cols])
        
        update_cols = [c for c in validated_cols if c != conflict_col]
        update_set = ", ".join([f"{c} = excluded.{c}" for c in update_cols])
        
        query = f"""INSERT INTO {table} ({cols_str}) VALUES ({placeholders})
ON CONFLICT({conflict_col}) DO UPDATE SET {update_set}"""
        
        return query
    
    @staticmethod
    def extract_params_from_where(
        where_clause: str,
        provided_params: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        if not where_clause:
            return {}
        
        param_names = re.findall(r':([a-zA-Z_][a-zA-Z0-9_]*)', where_clause)
        
        if not provided_params:
            return {name: None for name in param_names}
        
        return {name: provided_params.get(name) for name in param_names}
