
import os
import re
import sqlite3
from pathlib import Path
from typing import List, Dict, Any, Optional


def get_programgarden_data_path(workspace_path: Optional[str] = None) -> Path:
    if workspace_path:
        data_dir = Path(workspace_path)
        data_dir.mkdir(parents=True, exist_ok=True)
        return data_dir

    default = Path("/app/data")
    try:
        default.mkdir(parents=True, exist_ok=True)
        return default
    except (PermissionError, OSError):
        fallback = Path("./app/data")
        fallback.mkdir(parents=True, exist_ok=True)
        return fallback


def validate_filename(filename: str) -> bool:
    if ".." in filename or "/" in filename or "\\" in filename:
        return False
    if not re.match(r'^[\w\-\.]+$', filename):
        return False
    return True


def list_database_files(
    workspace_path: Optional[str] = None,
    file_extension: str = ".db"
) -> Dict[str, Any]:
    data_dir = get_programgarden_data_path(workspace_path)
    
    files = []
    for file_path in data_dir.glob(f"*{file_extension}"):
        if file_path.is_file():
            stat = file_path.stat()
            files.append({
                "name": file_path.name,
                "size": stat.st_size,
                "modified": int(stat.st_mtime),
            })
    
    files.sort(key=lambda x: x["modified"], reverse=True)
    
    return {"files": files}


def delete_database_file(
    filename: str,
    workspace_path: Optional[str] = None
) -> Dict[str, Any]:
    if not validate_filename(filename):
        return {
            "deleted": False,
            "error": "Invalid filename. Only alphanumeric characters, underscore, hyphen, and dot are allowed.",
        }
    
    data_dir = get_programgarden_data_path(workspace_path)
    file_path = data_dir / filename
    
    if not file_path.exists():
        return {
            "deleted": False,
            "error": f"File not found: {filename}",
        }
    
    if not file_path.is_file():
        return {
            "deleted": False,
            "error": f"Not a file: {filename}",
        }
    
    try:
        file_path.unlink()
        return {"deleted": True}
    except Exception as e:
        return {
            "deleted": False,
            "error": str(e),
        }


def list_tables(
    db_name: str,
    workspace_path: Optional[str] = None
) -> Dict[str, Any]:
    if not validate_filename(db_name):
        return {
            "tables": [],
            "error": "Invalid database name",
        }
    
    data_dir = get_programgarden_data_path(workspace_path)
    db_path = data_dir / db_name
    
    if not db_path.exists():
        return {
            "tables": [],
            "error": f"Database not found: {db_name}",
        }
    
    try:
        conn = sqlite3.connect(str(db_path))
        cursor = conn.cursor()
        
        cursor.execute("""
            SELECT name FROM sqlite_master 
            WHERE type='table' AND name NOT LIKE 'sqlite_%'
            ORDER BY name
        """)
        
        tables = [row[0] for row in cursor.fetchall()]
        conn.close()
        
        return {"tables": tables}
    except Exception as e:
        return {
            "tables": [],
            "error": str(e),
        }


def list_columns(
    db_name: str,
    table_name: str,
    workspace_path: Optional[str] = None
) -> Dict[str, Any]:
    if not validate_filename(db_name):
        return {
            "columns": [],
            "error": "Invalid database name",
        }
    
    if not re.match(r'^[\w]+$', table_name):
        return {
            "columns": [],
            "error": "Invalid table name",
        }
    
    data_dir = get_programgarden_data_path(workspace_path)
    db_path = data_dir / db_name
    
    if not db_path.exists():
        return {
            "columns": [],
            "error": f"Database not found: {db_name}",
        }
    
    try:
        conn = sqlite3.connect(str(db_path))
        cursor = conn.cursor()
        
        cursor.execute(f"PRAGMA table_info({table_name})")
        rows = cursor.fetchall()
        conn.close()
        
        if not rows:
            return {
                "columns": [],
                "error": f"Table not found: {table_name}",
            }
        
        columns = []
        for row in rows:
            columns.append({
                "name": row[1],
                "type": row[2] or "TEXT",
                "pk": bool(row[5]),
                "nullable": not bool(row[3]),
                "default": row[4],
            })
        
        return {"columns": columns}
    except Exception as e:
        return {
            "columns": [],
            "error": str(e),
        }


def create_table(
    db_name: str,
    table_name: str,
    columns: List[Dict[str, Any]],
    workspace_path: Optional[str] = None
) -> Dict[str, Any]:
    if not validate_filename(db_name):
        return {"created": False, "error": "Invalid database name"}
    
    if not re.match(r'^[\w]+$', table_name):
        return {"created": False, "error": "Invalid table name"}
    
    if not columns:
        return {"created": False, "error": "At least one column is required"}
    
    data_dir = get_programgarden_data_path(workspace_path)
    db_path = data_dir / db_name
    
    try:
        conn = sqlite3.connect(str(db_path))
        cursor = conn.cursor()
        
        col_defs = []
        for col in columns:
            name = col.get("name", "")
            col_type = col.get("type", "TEXT")
            is_pk = col.get("pk", False)
            
            if not re.match(r'^[\w]+$', name):
                conn.close()
                return {"created": False, "error": f"Invalid column name: {name}"}
            
            col_def = f"{name} {col_type}"
            if is_pk:
                col_def += " PRIMARY KEY"
            col_defs.append(col_def)
        
        sql = f"CREATE TABLE IF NOT EXISTS {table_name} ({', '.join(col_defs)})"
        cursor.execute(sql)
        conn.commit()
        conn.close()
        
        return {"created": True}
    except Exception as e:
        return {"created": False, "error": str(e)}


def api_list_databases(workspace_path: Optional[str] = None) -> Dict[str, Any]:
    return list_database_files(workspace_path)


def api_delete_database(
    filename: str,
    workspace_path: Optional[str] = None
) -> Dict[str, Any]:
    return delete_database_file(filename, workspace_path)


def api_list_tables(
    db_name: str,
    workspace_path: Optional[str] = None
) -> Dict[str, Any]:
    return list_tables(db_name, workspace_path)


def api_list_columns(
    db_name: str,
    table_name: str,
    workspace_path: Optional[str] = None
) -> Dict[str, Any]:
    return list_columns(db_name, table_name, workspace_path)


def api_create_table(
    db_name: str,
    table_name: str,
    columns: List[Dict[str, Any]],
    workspace_path: Optional[str] = None
) -> Dict[str, Any]:
    return create_table(db_name, table_name, columns, workspace_path)
