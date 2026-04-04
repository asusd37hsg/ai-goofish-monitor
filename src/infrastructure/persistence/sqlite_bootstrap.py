"""
SQLite 启动初始化。
"""
from __future__ import annotations

import threading

from src.infrastructure.persistence.sqlite_connection import init_schema, sqlite_connection

BOOTSTRAP_LOCK = threading.Lock()


def bootstrap_sqlite_storage(
    db_path: str | None = None,
) -> None:
    with BOOTSTRAP_LOCK:
        with sqlite_connection(db_path) as conn:
            init_schema(conn)
