"""
SQLite 连接与 schema 初始化。
"""
from __future__ import annotations

import os
import sqlite3
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path
from typing import Iterator

from src.infrastructure.persistence.storage_names import DEFAULT_DATABASE_PATH

try:
    from extensions.discovery.schema import (
        DISCOVERY_REQUIRED_COLUMNS,
        DISCOVERY_SCHEMA_STATEMENTS,
    )
except Exception:
    DISCOVERY_REQUIRED_COLUMNS = {}
    DISCOVERY_SCHEMA_STATEMENTS = ()


BUSY_TIMEOUT_MS = 5000

SCHEMA_STATEMENTS = (
    """
    CREATE TABLE IF NOT EXISTS app_metadata (
        key TEXT PRIMARY KEY,
        value TEXT NOT NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS tasks (
        id INTEGER PRIMARY KEY,
        task_name TEXT NOT NULL,
        enabled INTEGER NOT NULL,
        keyword TEXT NOT NULL,
        description TEXT,
        analyze_images INTEGER NOT NULL,
        max_pages INTEGER NOT NULL,
        personal_only INTEGER NOT NULL,
        min_price TEXT,
        max_price TEXT,
        cron TEXT,
        ai_prompt_base_file TEXT NOT NULL,
        ai_prompt_criteria_file TEXT NOT NULL,
        account_state_file TEXT,
        account_strategy TEXT NOT NULL,
        free_shipping INTEGER NOT NULL,
        new_publish_option TEXT,
        region TEXT,
        decision_mode TEXT NOT NULL,
        keyword_rules_json TEXT NOT NULL,
        is_running INTEGER NOT NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS result_items (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        result_filename TEXT NOT NULL,
        keyword TEXT NOT NULL,
        task_name TEXT NOT NULL,
        crawl_time TEXT NOT NULL,
        publish_time TEXT,
        price REAL,
        price_display TEXT,
        item_id TEXT,
        title TEXT,
        link TEXT,
        link_unique_key TEXT NOT NULL,
        seller_nickname TEXT,
        is_recommended INTEGER NOT NULL,
        analysis_source TEXT,
        keyword_hit_count INTEGER NOT NULL,
        raw_json TEXT NOT NULL,
        UNIQUE(result_filename, link_unique_key)
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS price_snapshots (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        keyword_slug TEXT NOT NULL,
        keyword TEXT NOT NULL,
        task_name TEXT NOT NULL,
        snapshot_time TEXT NOT NULL,
        snapshot_day TEXT NOT NULL,
        run_id TEXT NOT NULL,
        item_id TEXT NOT NULL,
        title TEXT,
        price REAL NOT NULL,
        price_display TEXT,
        tags_json TEXT NOT NULL,
        region TEXT,
        seller TEXT,
        publish_time TEXT,
        link TEXT,
        UNIQUE(keyword_slug, run_id, item_id)
    )
    """,
    "CREATE INDEX IF NOT EXISTS idx_tasks_name ON tasks(task_name)",
    """
    CREATE INDEX IF NOT EXISTS idx_results_filename_crawl
    ON result_items(result_filename, crawl_time DESC)
    """,
    """
    CREATE INDEX IF NOT EXISTS idx_results_filename_publish
    ON result_items(result_filename, publish_time DESC)
    """,
    """
    CREATE INDEX IF NOT EXISTS idx_results_filename_price
    ON result_items(result_filename, price DESC)
    """,
    """
    CREATE INDEX IF NOT EXISTS idx_results_filename_recommended
    ON result_items(result_filename, is_recommended, analysis_source, crawl_time DESC)
    """,
    """
    CREATE INDEX IF NOT EXISTS idx_snapshots_keyword_time
    ON price_snapshots(keyword_slug, snapshot_time DESC)
    """,
    """
    CREATE INDEX IF NOT EXISTS idx_snapshots_keyword_item_time
    ON price_snapshots(keyword_slug, item_id, snapshot_time DESC)
    """,
) + tuple(DISCOVERY_SCHEMA_STATEMENTS)


def get_database_path() -> str:
    return os.getenv("APP_DATABASE_FILE", DEFAULT_DATABASE_PATH)


def _prepare_database_file(path: str) -> None:
    Path(path).parent.mkdir(parents=True, exist_ok=True)


def _apply_pragmas(conn: sqlite3.Connection) -> None:
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA foreign_keys=ON")
    conn.execute(f"PRAGMA busy_timeout={BUSY_TIMEOUT_MS}")


def _table_exists(conn: sqlite3.Connection, table_name: str) -> bool:
    row = conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = ? LIMIT 1",
        (table_name,),
    ).fetchone()
    return row is not None


def _list_table_columns(conn: sqlite3.Connection, table_name: str) -> set[str]:
    return {
        str(row["name"])
        for row in conn.execute(f"PRAGMA table_info({table_name})").fetchall()
    }


def _drop_table_indexes(conn: sqlite3.Connection, table_name: str) -> None:
    for row in conn.execute(f"PRAGMA index_list({table_name})").fetchall():
        index_name = str(row["name"])
        if index_name.startswith("sqlite_autoindex"):
            continue
        conn.execute(f"DROP INDEX IF EXISTS {index_name}")


def _has_unique_index(conn: sqlite3.Connection, table_name: str, columns: tuple[str, ...]) -> bool:
    target = list(columns)
    for row in conn.execute(f"PRAGMA index_list({table_name})").fetchall():
        if int(row["unique"]) != 1:
            continue
        index_name = str(row["name"])
        indexed_columns = [
            str(info_row["name"])
            for info_row in conn.execute(f"PRAGMA index_info({index_name})").fetchall()
        ]
        if indexed_columns == target:
            return True
    return False


def _build_backup_table_name(conn: sqlite3.Connection, table_name: str) -> str:
    suffix = datetime.now().strftime("%Y%m%d%H%M%S")
    candidate = f"{table_name}__legacy_backup_{suffix}"
    counter = 1
    while _table_exists(conn, candidate):
        counter += 1
        candidate = f"{table_name}__legacy_backup_{suffix}_{counter}"
    return candidate


def _ensure_table_column(
    conn: sqlite3.Connection,
    *,
    table_name: str,
    column_name: str,
    definition_sql: str,
) -> None:
    if not _table_exists(conn, table_name):
        return
    existing_columns = _list_table_columns(conn, table_name)
    if column_name in existing_columns:
        return
    conn.execute(f"ALTER TABLE {table_name} ADD COLUMN {column_name} {definition_sql}")


def _ensure_discovery_jobs_additive_columns(conn: sqlite3.Connection) -> None:
    table_name = "discovery_jobs"
    _ensure_table_column(
        conn,
        table_name=table_name,
        column_name="runtime_summary_json",
        definition_sql="TEXT NOT NULL DEFAULT '{}'",
    )
    _ensure_table_column(
        conn,
        table_name=table_name,
        column_name="config_overrides_snapshot_json",
        definition_sql="TEXT NOT NULL DEFAULT '{}'",
    )


def _migrate_incompatible_discovery_tables(conn: sqlite3.Connection) -> None:
    for table_name, required_columns in DISCOVERY_REQUIRED_COLUMNS.items():
        if not _table_exists(conn, table_name):
            continue

        existing_columns = _list_table_columns(conn, table_name)
        if not required_columns.issubset(existing_columns):
            backup_table_name = _build_backup_table_name(conn, table_name)
            _drop_table_indexes(conn, table_name)
            conn.execute(f"ALTER TABLE {table_name} RENAME TO {backup_table_name}")
            continue

        if table_name in {"discovery_seed_keywords", "discovery_blacklist_keywords"} and not _has_unique_index(
            conn,
            table_name,
            ("normalized_keyword", "group_name"),
        ):
            backup_table_name = _build_backup_table_name(conn, table_name)
            _drop_table_indexes(conn, table_name)
            conn.execute(f"ALTER TABLE {table_name} RENAME TO {backup_table_name}")
            continue


def init_schema(conn: sqlite3.Connection) -> None:
    _ensure_discovery_jobs_additive_columns(conn)
    _migrate_incompatible_discovery_tables(conn)
    for statement in SCHEMA_STATEMENTS:
        conn.execute(statement)
    conn.commit()


@contextmanager
def sqlite_connection(
    db_path: str | None = None,
) -> Iterator[sqlite3.Connection]:
    path = db_path or get_database_path()
    _prepare_database_file(path)
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    try:
        _apply_pragmas(conn)
        yield conn
    finally:
        conn.close()
