"""
Discovery SQLite persistence.
"""
from __future__ import annotations

import json
import sqlite3
from datetime import datetime
from typing import Any

from extensions.discovery.models import (
    DiscoveryBlacklistKeyword,
    DiscoveryCandidateItem,
    DiscoveryCandidateSeller,
    DiscoveryJob,
    DiscoveryJobStatus,
    DiscoveryKeywordSource,
    DiscoveryPendingKeyword,
    DiscoveryRecordStatus,
    DiscoverySeedKeyword,
    normalize_keyword_text,
)
from extensions.discovery.runtime_summary import normalize_runtime_summary
from src.infrastructure.persistence.sqlite_connection import init_schema
from src.infrastructure.persistence.sqlite_bootstrap import bootstrap_sqlite_storage
from src.infrastructure.persistence.sqlite_connection import sqlite_connection


_VALID_SORT_DIRECTIONS = {"asc", "desc"}
_CANDIDATE_SORT_COLUMN_MAP = {
    "created_at": "created_at",
    "score_total": "COALESCE(score_total, 0)",
    "price": "COALESCE(price, 0)",
    "wants_count": "COALESCE(wants_count, 0)",
    "view_count": "COALESCE(view_count, 0)",
    "seller_feedback_count": "COALESCE(seller_feedback_count, 0)",
}
_SELLER_SORT_COLUMN_MAP = {
    "created_at": "created_at",
    "score_total": "COALESCE(score_total, 0)",
    "average_candidate_score": "COALESCE(average_candidate_score, 0)",
    "candidate_item_count": "COALESCE(candidate_item_count, 0)",
    "virtual_item_count": "COALESCE(virtual_item_count, 0)",
    "feedback_count": "COALESCE(feedback_count, 0)",
}


def _iso(value: datetime | None) -> str | None:
    return value.isoformat() if value is not None else None


def _parse_datetime(value: str | None) -> datetime | None:
    if not value:
        return None
    return datetime.fromisoformat(value)


def _dump_json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False)


def _load_json(value: str | None, default: Any) -> Any:
    if value is None or value == "":
        return default
    return json.loads(value)


def _bool_to_int(value: bool | None) -> int | None:
    if value is None:
        return None
    return 1 if value else 0


def _int_to_bool(value: Any) -> bool | None:
    if value is None:
        return None
    return bool(value)


def _sanitize_candidate_score_breakdown(value: Any) -> dict[str, Any]:
    payload = _load_json(value, {})
    if not isinstance(payload, dict):
        return {}
    payload.pop("seller_specialization", None)
    return payload


def _sanitize_candidate_reason_payload(value: Any) -> dict[str, Any]:
    payload = _load_json(value, {})
    if not isinstance(payload, dict):
        return {}
    ai_payload = payload.get("ai")
    if not isinstance(ai_payload, dict):
        return payload
    ai_payload.pop("seller_specialization_level", None)
    evidence = ai_payload.get("evidence")
    if isinstance(evidence, dict):
        evidence.pop("seller_specialization", None)
    return payload


def _normalize_sort_direction(sort_order: str | None, *, default: str) -> str:
    if sort_order is None:
        return default.upper()
    direction = str(sort_order).strip().lower()
    if direction not in _VALID_SORT_DIRECTIONS:
        raise ValueError("invalid sort_order")
    return direction.upper()


def _resolve_sort_column(
    sort_by: str | None,
    *,
    default_key: str,
    column_map: dict[str, str],
) -> str:
    if sort_by is None:
        return column_map[default_key]
    key = str(sort_by).strip()
    column = column_map.get(key)
    if column is None:
        raise ValueError("invalid sort_by")
    return column


class DiscoveryStore:
    def __init__(self, db_path: str | None = None):
        self.db_path = db_path
        bootstrap_sqlite_storage(self.db_path)

    def _connect(self):
        with sqlite_connection(self.db_path) as conn:
            init_schema(conn)
        return sqlite_connection(self.db_path)

    def save_job(self, job: DiscoveryJob) -> DiscoveryJob:
        payload = {
            "job_id": job.job_id,
            "job_name": job.job_name,
            "group_name": job.group_name or job.job_name,
            "status": job.status,
            "seed_count": job.seed_count,
            "candidate_count": job.candidate_count,
            "seller_count": job.seller_count,
            "runtime_summary_json": _dump_json(normalize_runtime_summary(job.runtime_summary)),
            "config_snapshot_json": _dump_json(job.config_snapshot),
            "config_overrides_snapshot_json": _dump_json(job.config_overrides_snapshot),
            "seed_keywords_snapshot_json": _dump_json(job.seed_keywords_snapshot),
            "error_message": job.error_message,
            "started_at": _iso(job.started_at),
            "paused_at": _iso(job.paused_at),
            "finished_at": _iso(job.finished_at),
            "created_at": _iso(job.created_at),
            "updated_at": _iso(job.updated_at),
        }
        with self._connect() as conn:
            if job.id is None:
                cursor = conn.execute(
                    """
                    INSERT INTO discovery_jobs (
                        job_id, job_name, group_name, status, seed_count, candidate_count,
                        seller_count, runtime_summary_json, config_snapshot_json, config_overrides_snapshot_json,
                        seed_keywords_snapshot_json,
                        error_message, started_at, paused_at, finished_at, created_at, updated_at
                    ) VALUES (
                        :job_id, :job_name, :group_name, :status, :seed_count, :candidate_count,
                        :seller_count, :runtime_summary_json, :config_snapshot_json, :config_overrides_snapshot_json,
                        :seed_keywords_snapshot_json,
                        :error_message, :started_at, :paused_at, :finished_at, :created_at, :updated_at
                    )
                    """,
                    payload,
                )
                conn.commit()
                return job.model_copy(update={"id": int(cursor.lastrowid)})

            payload["id"] = job.id
            conn.execute(
                """
                UPDATE discovery_jobs
                SET job_name = :job_name,
                    group_name = :group_name,
                    status = :status,
                    seed_count = :seed_count,
                    candidate_count = :candidate_count,
                    seller_count = :seller_count,
                    runtime_summary_json = :runtime_summary_json,
                    config_snapshot_json = :config_snapshot_json,
                    config_overrides_snapshot_json = :config_overrides_snapshot_json,
                    seed_keywords_snapshot_json = :seed_keywords_snapshot_json,
                    error_message = :error_message,
                    started_at = :started_at,
                    paused_at = :paused_at,
                    finished_at = :finished_at,
                    created_at = :created_at,
                    updated_at = :updated_at
                WHERE id = :id
                """,
                payload,
            )
            conn.commit()
        return job

    def get_job(self, job_id: str) -> DiscoveryJob | None:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM discovery_jobs WHERE job_id = ? LIMIT 1",
                (job_id,),
            ).fetchone()
        return _row_to_job(row) if row else None

    def list_jobs(self) -> list[DiscoveryJob]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM discovery_jobs ORDER BY created_at DESC, id DESC"
            ).fetchall()
        return [_row_to_job(row) for row in rows]

    def list_jobs_by_status(self, *statuses: DiscoveryJobStatus | str) -> list[DiscoveryJob]:
        normalized = [str(status.value if isinstance(status, DiscoveryJobStatus) else status) for status in statuses]
        if not normalized:
            return []
        placeholders = ", ".join("?" for _ in normalized)
        with self._connect() as conn:
            rows = conn.execute(
                f"SELECT * FROM discovery_jobs WHERE status IN ({placeholders}) ORDER BY created_at DESC, id DESC",
                tuple(normalized),
            ).fetchall()
        return [_row_to_job(row) for row in rows]

    def delete_job(self, job_id: str) -> bool:
        with self._connect() as conn:
            cursor = conn.execute("DELETE FROM discovery_jobs WHERE job_id = ?", (job_id,))
            conn.commit()
        return cursor.rowcount > 0

    def save_candidate(self, candidate: DiscoveryCandidateItem) -> DiscoveryCandidateItem:
        payload = {
            "job_id": candidate.job_id,
            "group_name": candidate.group_name,
            "record_status": candidate.record_status,
            "source_type": candidate.source_type,
            "source_keyword": candidate.source_keyword,
            "source_seller_id": candidate.source_seller_id,
            "item_id": candidate.item_id,
            "seller_id": candidate.seller_id,
            "seller_nickname": candidate.seller_nickname,
            "title": candidate.title,
            "description": candidate.description,
            "price": candidate.price,
            "price_text": candidate.price_text,
            "wants_count": candidate.wants_count,
            "view_count": candidate.view_count,
            "seller_feedback_count": candidate.seller_feedback_count,
            "image_url": candidate.image_url,
            "item_url": candidate.item_url,
            "is_virtual": _bool_to_int(candidate.is_virtual),
            "is_copyable": _bool_to_int(candidate.is_copyable),
            "has_demand": _bool_to_int(candidate.has_demand),
            "price_pass": _bool_to_int(candidate.price_pass),
            "hard_filter_reason": candidate.hard_filter_reason,
            "score_total": candidate.score_total,
            "score_breakdown_json": _dump_json(candidate.score_breakdown),
            "summary": candidate.summary,
            "reason_payload_json": _dump_json(candidate.reason_payload),
            "raw_payload_json": _dump_json(candidate.raw_payload),
            "created_at": _iso(candidate.created_at),
            "updated_at": _iso(candidate.updated_at),
        }
        with self._connect() as conn:
            if candidate.id is None:
                cursor = conn.execute(
                    """
                    INSERT INTO discovery_candidates (
                        job_id, group_name, record_status, source_type, source_keyword, source_seller_id,
                        item_id, seller_id, seller_nickname, title, description, price, price_text,
                        wants_count, view_count, seller_feedback_count, image_url, item_url,
                        is_virtual, is_copyable, has_demand, price_pass,
                        hard_filter_reason, score_total,
                        score_breakdown_json, summary, reason_payload_json, raw_payload_json,
                        created_at, updated_at
                    ) VALUES (
                        :job_id, :group_name, :record_status, :source_type, :source_keyword, :source_seller_id,
                        :item_id, :seller_id, :seller_nickname, :title, :description, :price, :price_text,
                        :wants_count, :view_count, :seller_feedback_count, :image_url, :item_url,
                        :is_virtual, :is_copyable, :has_demand, :price_pass,
                        :hard_filter_reason, :score_total,
                        :score_breakdown_json, :summary, :reason_payload_json, :raw_payload_json,
                        :created_at, :updated_at
                    )
                    """,
                    payload,
                )
                conn.commit()
                return candidate.model_copy(update={"id": int(cursor.lastrowid)})

            payload["id"] = candidate.id
            conn.execute(
                """
                UPDATE discovery_candidates
                SET group_name = :group_name,
                    record_status = :record_status,
                    source_type = :source_type,
                    source_keyword = :source_keyword,
                    source_seller_id = :source_seller_id,
                    item_id = :item_id,
                    seller_id = :seller_id,
                    seller_nickname = :seller_nickname,
                    title = :title,
                    description = :description,
                    price = :price,
                    price_text = :price_text,
                    wants_count = :wants_count,
                    view_count = :view_count,
                    seller_feedback_count = :seller_feedback_count,
                    image_url = :image_url,
                    item_url = :item_url,
                    is_virtual = :is_virtual,
                    is_copyable = :is_copyable,
                    has_demand = :has_demand,
                    price_pass = :price_pass,
                    hard_filter_reason = :hard_filter_reason,
                    score_total = :score_total,
                    score_breakdown_json = :score_breakdown_json,
                    summary = :summary,
                    reason_payload_json = :reason_payload_json,
                    raw_payload_json = :raw_payload_json,
                    created_at = :created_at,
                    updated_at = :updated_at
                WHERE id = :id
                """,
                payload,
            )
            conn.commit()
        return candidate

    def get_candidate(self, record_id: int) -> DiscoveryCandidateItem | None:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM discovery_candidates WHERE id = ? LIMIT 1",
                (record_id,),
            ).fetchone()
        return _row_to_candidate(row) if row else None

    def _build_candidate_order_clause(self, sort_by: str | None, sort_order: str | None) -> str:
        direction = _normalize_sort_direction(sort_order, default="desc")
        column = _resolve_sort_column(
            sort_by,
            default_key="created_at",
            column_map=_CANDIDATE_SORT_COLUMN_MAP,
        )
        return f"{column} {direction}, id {direction}"

    def list_candidates(
        self,
        *,
        job_id: str | None = None,
        group_name: str | None = None,
        seller_id: str | None = None,
        sort_by: str | None = None,
        sort_order: str | None = None,
    ) -> list[DiscoveryCandidateItem]:
        sql = "SELECT * FROM discovery_candidates"
        clauses: list[str] = []
        params: list[Any] = []
        if job_id is not None:
            clauses.append("job_id = ?")
            params.append(job_id)
        if group_name is not None:
            clauses.append("group_name = ?")
            params.append(group_name)
        if seller_id is not None:
            clauses.append("(seller_id = ? OR source_seller_id = ?)")
            params.extend([seller_id, seller_id])
        if clauses:
            sql += " WHERE " + " AND ".join(clauses)
        order_clause = self._build_candidate_order_clause(sort_by, sort_order)
        sql += f" ORDER BY {order_clause}"
        with self._connect() as conn:
            rows = conn.execute(sql, tuple(params)).fetchall()
        return [_row_to_candidate(row) for row in rows]

    def count_candidates(self, *, job_id: str | None = None) -> int:
        sql = "SELECT COUNT(1) AS total FROM discovery_candidates"
        params: list[Any] = []
        if job_id is not None:
            sql += " WHERE job_id = ?"
            params.append(job_id)
        with self._connect() as conn:
            row = conn.execute(sql, tuple(params)).fetchone()
        if row is None:
            return 0
        return int(row["total"])

    def delete_candidate(self, record_id: int) -> bool:
        return self._delete_generic("discovery_candidates", record_id)

    def list_candidate_groups(self, *, job_id: str) -> list[str]:
        return self._list_groups("discovery_candidates", job_id=job_id)

    def delete_candidate_group(self, *, job_id: str, group_name: str) -> int:
        return self._delete_group("discovery_candidates", job_id=job_id, group_name=group_name)

    def save_seller(self, seller: DiscoveryCandidateSeller) -> DiscoveryCandidateSeller:
        payload = {
            "job_id": seller.job_id,
            "group_name": seller.group_name,
            "record_status": seller.record_status,
            "seller_id": seller.seller_id,
            "seller_nickname": seller.seller_nickname,
            "seller_url": seller.seller_url,
            "source_item_id": seller.source_item_id,
            "candidate_item_count": seller.candidate_item_count,
            "virtual_item_count": seller.virtual_item_count,
            "feedback_count": seller.feedback_count,
            "average_candidate_score": seller.average_candidate_score,
            "score_total": seller.score_total,
            "score_breakdown_json": _dump_json(seller.score_breakdown),
            "summary": seller.summary,
            "theme_summary": seller.theme_summary,
            "raw_payload_json": _dump_json(seller.raw_payload),
            "created_at": _iso(seller.created_at),
            "updated_at": _iso(seller.updated_at),
        }
        with self._connect() as conn:
            if seller.id is None:
                cursor = conn.execute(
                    """
                    INSERT INTO discovery_sellers (
                        job_id, group_name, record_status, seller_id, seller_nickname, seller_url,
                        source_item_id, candidate_item_count, virtual_item_count, feedback_count,
                        average_candidate_score, score_total, score_breakdown_json, summary,
                        theme_summary, raw_payload_json, created_at, updated_at
                    ) VALUES (
                        :job_id, :group_name, :record_status, :seller_id, :seller_nickname, :seller_url,
                        :source_item_id, :candidate_item_count, :virtual_item_count, :feedback_count,
                        :average_candidate_score, :score_total, :score_breakdown_json, :summary,
                        :theme_summary, :raw_payload_json, :created_at, :updated_at
                    )
                    """,
                    payload,
                )
                conn.commit()
                return seller.model_copy(update={"id": int(cursor.lastrowid)})

            payload["id"] = seller.id
            conn.execute(
                """
                UPDATE discovery_sellers
                SET group_name = :group_name,
                    record_status = :record_status,
                    seller_nickname = :seller_nickname,
                    seller_url = :seller_url,
                    source_item_id = :source_item_id,
                    candidate_item_count = :candidate_item_count,
                    virtual_item_count = :virtual_item_count,
                    feedback_count = :feedback_count,
                    average_candidate_score = :average_candidate_score,
                    score_total = :score_total,
                    score_breakdown_json = :score_breakdown_json,
                    summary = :summary,
                    theme_summary = :theme_summary,
                    raw_payload_json = :raw_payload_json,
                    created_at = :created_at,
                    updated_at = :updated_at
                WHERE id = :id
                """,
                payload,
            )
            conn.commit()
        return seller

    def get_seller(self, record_id: int) -> DiscoveryCandidateSeller | None:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM discovery_sellers WHERE id = ? LIMIT 1",
                (record_id,),
            ).fetchone()
        return _row_to_seller(row) if row else None

    def _build_seller_order_clause(self, sort_by: str | None, sort_order: str | None) -> str:
        direction = _normalize_sort_direction(sort_order, default="desc")
        resolved_sort_by = str(sort_by).strip() if sort_by is not None else "score_total"
        column = _resolve_sort_column(
            sort_by,
            default_key="score_total",
            column_map=_SELLER_SORT_COLUMN_MAP,
        )
        if resolved_sort_by == "score_total":
            secondary = f", COALESCE(candidate_item_count, 0) {direction}"
        else:
            secondary = ""
        return f"{column} {direction}{secondary}, id {direction}"

    def list_sellers(
        self,
        *,
        job_id: str | None = None,
        group_name: str | None = None,
        sort_by: str | None = None,
        sort_order: str | None = None,
    ) -> list[DiscoveryCandidateSeller]:
        sql = "SELECT * FROM discovery_sellers"
        clauses: list[str] = []
        params: list[Any] = []
        if job_id is not None:
            clauses.append("job_id = ?")
            params.append(job_id)
        if group_name is not None:
            clauses.append("group_name = ?")
            params.append(group_name)
        if clauses:
            sql += " WHERE " + " AND ".join(clauses)
        order_clause = self._build_seller_order_clause(sort_by, sort_order)
        sql += f" ORDER BY {order_clause}"
        with self._connect() as conn:
            rows = conn.execute(sql, tuple(params)).fetchall()
        return [_row_to_seller(row) for row in rows]

    def delete_seller(self, record_id: int) -> bool:
        return self._delete_generic("discovery_sellers", record_id)

    def list_seller_groups(self, *, job_id: str) -> list[str]:
        return self._list_groups("discovery_sellers", job_id=job_id)

    def delete_seller_group(self, *, job_id: str, group_name: str) -> int:
        return self._delete_group("discovery_sellers", job_id=job_id, group_name=group_name)

    def save_seed_keyword(self, record: DiscoverySeedKeyword) -> DiscoverySeedKeyword:
        return self._save_keyword_record("discovery_seed_keywords", record)

    def get_seed_keyword(self, record_id: int) -> DiscoverySeedKeyword | None:
        return self._get_keyword_record("discovery_seed_keywords", DiscoverySeedKeyword, record_id)

    def list_seed_keywords(
        self,
        *,
        group_name: str | None = None,
        enabled_only: bool = False,
        enabled: bool | None = None,
    ) -> list[DiscoverySeedKeyword]:
        return self._list_keyword_records(
            "discovery_seed_keywords",
            DiscoverySeedKeyword,
            group_name=group_name,
            enabled_only=enabled_only,
            enabled=enabled,
        )

    def list_seed_keyword_groups(self) -> list[str]:
        return self._list_keyword_groups("discovery_seed_keywords")

    def delete_seed_keyword(self, record_id: int) -> bool:
        return self._delete_generic("discovery_seed_keywords", record_id)

    def delete_seed_keyword_group(self, group_name: str) -> int:
        return self._delete_keyword_group("discovery_seed_keywords", group_name)

    def import_seed_keywords(
        self,
        *,
        text: str,
        group_name: str,
        enabled: bool = True,
        notes: str | None = None,
        source_ref: str | None = None,
    ) -> dict[str, Any]:
        return self._import_keywords(
            "discovery_seed_keywords",
            text=text,
            group_name=group_name,
            enabled=enabled,
            notes=notes,
            source_ref=source_ref,
            model_cls=DiscoverySeedKeyword,
        )

    def export_seed_keywords(
        self,
        *,
        group_name: str | None = None,
        enabled: bool | None = None,
    ) -> str:
        return self._export_keywords(
            "discovery_seed_keywords",
            group_name=group_name,
            enabled=enabled,
        )

    def save_blacklist_keyword(self, record: DiscoveryBlacklistKeyword) -> DiscoveryBlacklistKeyword:
        return self._save_keyword_record("discovery_blacklist_keywords", record)

    def get_blacklist_keyword(self, record_id: int) -> DiscoveryBlacklistKeyword | None:
        return self._get_keyword_record("discovery_blacklist_keywords", DiscoveryBlacklistKeyword, record_id)

    def list_blacklist_keywords(
        self,
        *,
        group_name: str | None = None,
        enabled_only: bool = False,
        enabled: bool | None = None,
    ) -> list[DiscoveryBlacklistKeyword]:
        return self._list_keyword_records(
            "discovery_blacklist_keywords",
            DiscoveryBlacklistKeyword,
            group_name=group_name,
            enabled_only=enabled_only,
            enabled=enabled,
        )

    def list_blacklist_keyword_groups(self) -> list[str]:
        return self._list_keyword_groups("discovery_blacklist_keywords")

    def delete_blacklist_keyword(self, record_id: int) -> bool:
        return self._delete_generic("discovery_blacklist_keywords", record_id)

    def delete_blacklist_keyword_group(self, group_name: str) -> int:
        return self._delete_keyword_group("discovery_blacklist_keywords", group_name)

    def import_blacklist_keywords(
        self,
        *,
        text: str,
        group_name: str,
        enabled: bool = True,
        notes: str | None = None,
        source_ref: str | None = None,
        search_behavior: str = "exclude",
        score_behavior: str = "reject",
    ) -> dict[str, Any]:
        return self._import_keywords(
            "discovery_blacklist_keywords",
            text=text,
            group_name=group_name,
            enabled=enabled,
            notes=notes,
            source_ref=source_ref,
            model_cls=DiscoveryBlacklistKeyword,
            extra_fields={
                "search_behavior": search_behavior,
                "score_behavior": score_behavior,
            },
        )

    def export_blacklist_keywords(
        self,
        *,
        group_name: str | None = None,
        enabled: bool | None = None,
    ) -> str:
        return self._export_keywords(
            "discovery_blacklist_keywords",
            group_name=group_name,
            enabled=enabled,
        )

    def save_pending_keyword(self, record: DiscoveryPendingKeyword) -> DiscoveryPendingKeyword:
        payload = {
            "job_id": record.job_id,
            "keyword": record.keyword,
            "normalized_keyword": normalize_keyword_text(record.keyword),
            "group_name": record.group_name,
            "enabled": _bool_to_int(record.enabled),
            "record_status": record.record_status,
            "source_type": record.source_type,
            "source_ref": record.source_ref,
            "source_record_type": record.source_record_type,
            "source_record_id": record.source_record_id,
            "context_text": record.context_text,
            "notes": record.notes,
            "created_at": _iso(record.created_at),
            "updated_at": _iso(record.updated_at),
        }
        with self._connect() as conn:
            if record.id is None:
                cursor = conn.execute(
                    """
                    INSERT INTO discovery_pending_keywords (
                        job_id, keyword, normalized_keyword, group_name, enabled, record_status,
                        source_type, source_ref, source_record_type, source_record_id, context_text,
                        notes, created_at, updated_at
                    ) VALUES (
                        :job_id, :keyword, :normalized_keyword, :group_name, :enabled, :record_status,
                        :source_type, :source_ref, :source_record_type, :source_record_id, :context_text,
                        :notes, :created_at, :updated_at
                    )
                    """,
                    payload,
                )
                conn.commit()
                return record.model_copy(update={"id": int(cursor.lastrowid)})

            payload["id"] = record.id
            conn.execute(
                """
                UPDATE discovery_pending_keywords
                SET job_id = :job_id,
                    keyword = :keyword,
                    normalized_keyword = :normalized_keyword,
                    group_name = :group_name,
                    enabled = :enabled,
                    record_status = :record_status,
                    source_type = :source_type,
                    source_ref = :source_ref,
                    source_record_type = :source_record_type,
                    source_record_id = :source_record_id,
                    context_text = :context_text,
                    notes = :notes,
                    created_at = :created_at,
                    updated_at = :updated_at
                WHERE id = :id
                """,
                payload,
            )
            conn.commit()
        return record

    def get_pending_keyword(self, record_id: int) -> DiscoveryPendingKeyword | None:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM discovery_pending_keywords WHERE id = ? LIMIT 1",
                (record_id,),
            ).fetchone()
        return _row_to_pending_keyword(row) if row else None

    def list_pending_keywords(
        self,
        *,
        job_id: str | None = None,
        group_name: str | None = None,
        record_status: str | None = DiscoveryRecordStatus.PENDING,
    ) -> list[DiscoveryPendingKeyword]:
        sql = "SELECT * FROM discovery_pending_keywords"
        clauses: list[str] = []
        params: list[Any] = []
        if job_id is not None:
            clauses.append("job_id = ?")
            params.append(job_id)
        if group_name is not None:
            clauses.append("group_name = ?")
            params.append(group_name)
        if record_status is not None:
            clauses.append("record_status = ?")
            params.append(record_status)
        if clauses:
            sql += " WHERE " + " AND ".join(clauses)
        sql += " ORDER BY created_at DESC, id DESC"
        with self._connect() as conn:
            rows = conn.execute(sql, tuple(params)).fetchall()
        return [_row_to_pending_keyword(row) for row in rows]

    def delete_pending_keyword(self, record_id: int) -> bool:
        return self._delete_generic("discovery_pending_keywords", record_id)

    def list_pending_keyword_groups(
        self,
        *,
        job_id: str | None = None,
        record_status: str | None = DiscoveryRecordStatus.PENDING,
    ) -> list[str]:
        clauses: list[str] = []
        params: list[Any] = []
        if job_id is not None:
            clauses.append("job_id = ?")
            params.append(job_id)
        if record_status is not None:
            clauses.append("record_status = ?")
            params.append(record_status)
        sql = "SELECT group_name FROM discovery_pending_keywords"
        if clauses:
            sql += " WHERE " + " AND ".join(clauses)
        sql += " GROUP BY group_name ORDER BY group_name COLLATE NOCASE ASC"
        with self._connect() as conn:
            rows = conn.execute(sql, tuple(params)).fetchall()
        return [str(row["group_name"]) for row in rows]

    def delete_pending_keyword_group(
        self,
        *,
        job_id: str | None = None,
        group_name: str,
        record_status: str | None = DiscoveryRecordStatus.PENDING,
    ) -> int:
        clauses = ["group_name = ?"]
        params: list[Any] = [group_name]
        if job_id is not None:
            clauses.append("job_id = ?")
            params.append(job_id)
        if record_status is not None:
            clauses.append("record_status = ?")
            params.append(record_status)
        sql = "DELETE FROM discovery_pending_keywords WHERE " + " AND ".join(clauses)
        with self._connect() as conn:
            cursor = conn.execute(sql, tuple(params))
            conn.commit()
        return int(cursor.rowcount or 0)

    def import_pending_keywords_to_seeds(
        self,
        *,
        record_ids: list[int],
        target_group: str | None = None,
        enabled: bool = True,
    ) -> dict[str, Any]:
        imported_count = 0
        skipped_count = 0
        errors: list[str] = []
        imported_records: list[DiscoverySeedKeyword] = []

        with self._connect() as conn:
            for record_id in record_ids:
                row = conn.execute(
                    "SELECT * FROM discovery_pending_keywords WHERE id = ? LIMIT 1",
                    (record_id,),
                ).fetchone()
                if row is None:
                    errors.append(f"pending keyword not found: {record_id}")
                    continue

                pending = _row_to_pending_keyword(row)
                destination_group = target_group or pending.group_name
                seed_record = DiscoverySeedKeyword(
                    keyword=pending.keyword,
                    group_name=destination_group,
                    enabled=enabled,
                    record_status=DiscoveryRecordStatus.APPROVED,
                    source_type=pending.source_type or DiscoveryKeywordSource.IMPORT,
                    source_ref=pending.source_ref,
                    notes=pending.notes,
                )
                payload = {
                    "keyword": seed_record.keyword,
                    "normalized_keyword": normalize_keyword_text(seed_record.keyword),
                    "group_name": seed_record.group_name,
                    "enabled": _bool_to_int(seed_record.enabled),
                    "record_status": seed_record.record_status,
                    "source_type": seed_record.source_type,
                    "source_ref": seed_record.source_ref,
                    "notes": seed_record.notes,
                    "created_at": _iso(seed_record.created_at),
                    "updated_at": _iso(seed_record.updated_at),
                }
                try:
                    cursor = conn.execute(
                        """
                        INSERT INTO discovery_seed_keywords (
                            keyword, normalized_keyword, group_name, enabled, record_status,
                            source_type, source_ref, notes, created_at, updated_at
                        ) VALUES (
                            :keyword, :normalized_keyword, :group_name, :enabled, :record_status,
                            :source_type, :source_ref, :notes, :created_at, :updated_at
                        )
                        """,
                        payload,
                    )
                except sqlite3.IntegrityError:
                    skipped_count += 1
                    continue

                imported_count += 1
                imported_records.append(seed_record.model_copy(update={"id": int(cursor.lastrowid)}))
                conn.execute(
                    """
                    UPDATE discovery_pending_keywords
                    SET record_status = ?, updated_at = ?
                    WHERE id = ?
                    """,
                    (
                        DiscoveryRecordStatus.IMPORTED,
                        _iso(datetime.now().astimezone()),
                        record_id,
                    ),
                )

            conn.commit()

        return {
            "imported_count": imported_count,
            "skipped_count": skipped_count,
            "errors": errors,
            "records": imported_records,
        }

    def _save_keyword_record(self, table_name: str, record):
        payload = {
            "keyword": record.keyword,
            "normalized_keyword": normalize_keyword_text(record.keyword),
            "group_name": record.group_name,
            "enabled": _bool_to_int(record.enabled),
            "record_status": record.record_status,
            "source_type": record.source_type,
            "source_ref": record.source_ref,
            "notes": record.notes,
            "created_at": _iso(record.created_at),
            "updated_at": _iso(record.updated_at),
        }
        if table_name == "discovery_blacklist_keywords":
            payload["search_behavior"] = record.search_behavior
            payload["score_behavior"] = record.score_behavior

        with self._connect() as conn:
            if record.id is None:
                if table_name == "discovery_blacklist_keywords":
                    cursor = conn.execute(
                        """
                        INSERT INTO discovery_blacklist_keywords (
                            keyword, normalized_keyword, group_name, enabled, record_status,
                            source_type, source_ref, search_behavior, score_behavior,
                            notes, created_at, updated_at
                        ) VALUES (
                            :keyword, :normalized_keyword, :group_name, :enabled, :record_status,
                            :source_type, :source_ref, :search_behavior, :score_behavior,
                            :notes, :created_at, :updated_at
                        )
                        """,
                        payload,
                    )
                else:
                    cursor = conn.execute(
                        """
                        INSERT INTO discovery_seed_keywords (
                            keyword, normalized_keyword, group_name, enabled, record_status,
                            source_type, source_ref, notes, created_at, updated_at
                        ) VALUES (
                            :keyword, :normalized_keyword, :group_name, :enabled, :record_status,
                            :source_type, :source_ref, :notes, :created_at, :updated_at
                        )
                        """,
                        payload,
                    )
                conn.commit()
                return record.model_copy(
                    update={
                        "id": int(cursor.lastrowid),
                        "normalized_keyword": payload["normalized_keyword"],
                    }
                )

            payload["id"] = record.id
            if table_name == "discovery_blacklist_keywords":
                conn.execute(
                    """
                    UPDATE discovery_blacklist_keywords
                    SET keyword = :keyword,
                        normalized_keyword = :normalized_keyword,
                        group_name = :group_name,
                        enabled = :enabled,
                        record_status = :record_status,
                        source_type = :source_type,
                        source_ref = :source_ref,
                        search_behavior = :search_behavior,
                        score_behavior = :score_behavior,
                        notes = :notes,
                        created_at = :created_at,
                        updated_at = :updated_at
                    WHERE id = :id
                    """,
                    payload,
                )
            else:
                conn.execute(
                    """
                    UPDATE discovery_seed_keywords
                    SET keyword = :keyword,
                        normalized_keyword = :normalized_keyword,
                        group_name = :group_name,
                        enabled = :enabled,
                        record_status = :record_status,
                        source_type = :source_type,
                        source_ref = :source_ref,
                        notes = :notes,
                        created_at = :created_at,
                        updated_at = :updated_at
                    WHERE id = :id
                    """,
                    payload,
                )
            conn.commit()
        return record.model_copy(update={"normalized_keyword": payload["normalized_keyword"]})

    def _get_keyword_record(self, table_name: str, model_cls, record_id: int):
        with self._connect() as conn:
            row = conn.execute(
                f"SELECT * FROM {table_name} WHERE id = ? LIMIT 1",
                (record_id,),
            ).fetchone()
        return _row_to_keyword(row, model_cls) if row else None

    def _list_keyword_records(
        self,
        table_name: str,
        model_cls,
        *,
        group_name: str | None = None,
        enabled_only: bool = False,
        enabled: bool | None = None,
    ):
        clauses: list[str] = []
        params: list[Any] = []

        if group_name is not None:
            clauses.append("group_name = ?")
            params.append(group_name)

        if enabled is not None:
            clauses.append("enabled = ?")
            params.append(_bool_to_int(enabled))
        elif enabled_only:
            clauses.append("enabled = 1")

        sql = f"SELECT * FROM {table_name}"
        if clauses:
            sql += " WHERE " + " AND ".join(clauses)
        sql += " ORDER BY group_name ASC, created_at DESC, id DESC"

        with self._connect() as conn:
            rows = conn.execute(sql, tuple(params)).fetchall()
        return [_row_to_keyword(row, model_cls) for row in rows]

    def _list_keyword_groups(self, table_name: str) -> list[str]:
        with self._connect() as conn:
            rows = conn.execute(
                f"""
                SELECT group_name
                FROM {table_name}
                GROUP BY group_name
                ORDER BY group_name COLLATE NOCASE ASC
                """
            ).fetchall()
        return [str(row["group_name"]) for row in rows]

    def _list_groups(self, table_name: str, *, job_id: str) -> list[str]:
        with self._connect() as conn:
            rows = conn.execute(
                f"""
                SELECT group_name
                FROM {table_name}
                WHERE job_id = ?
                GROUP BY group_name
                ORDER BY group_name COLLATE NOCASE ASC
                """,
                (job_id,),
            ).fetchall()
        return [str(row["group_name"]) for row in rows]

    def _delete_group(self, table_name: str, *, job_id: str, group_name: str) -> int:
        with self._connect() as conn:
            cursor = conn.execute(
                f"DELETE FROM {table_name} WHERE job_id = ? AND group_name = ?",
                (job_id, group_name),
            )
            conn.commit()
        return int(cursor.rowcount or 0)

    def _delete_keyword_group(self, table_name: str, group_name: str) -> int:
        with self._connect() as conn:
            cursor = conn.execute(
                f"DELETE FROM {table_name} WHERE group_name = ?",
                (group_name,),
            )
            conn.commit()
        return int(cursor.rowcount or 0)

    def _import_keywords(
        self,
        table_name: str,
        *,
        text: str,
        group_name: str,
        enabled: bool,
        notes: str | None,
        source_ref: str | None,
        model_cls,
        extra_fields: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        lines = str(text or "").splitlines()
        seen: set[str] = set()
        created_ids: list[int] = []
        ignored_existing = 0
        ignored_empty = 0
        ignored_duplicate = 0

        with self._connect() as conn:
            for line in lines:
                keyword = " ".join(str(line or "").strip().split())
                normalized = normalize_keyword_text(keyword)
                if not keyword:
                    ignored_empty += 1
                    continue
                if normalized in seen:
                    ignored_duplicate += 1
                    continue
                seen.add(normalized)

                payload = {
                    "keyword": keyword,
                    "normalized_keyword": normalized,
                    "group_name": group_name,
                    "enabled": _bool_to_int(enabled),
                    "record_status": "approved",
                    "source_type": "import",
                    "source_ref": source_ref,
                    "notes": notes,
                    "created_at": _iso(datetime.now().astimezone()),
                    "updated_at": _iso(datetime.now().astimezone()),
                }
                if extra_fields:
                    payload.update(extra_fields)

                exists = conn.execute(
                    f"SELECT 1 FROM {table_name} WHERE normalized_keyword = ? AND group_name = ? LIMIT 1",
                    (normalized, group_name),
                ).fetchone()
                if exists is not None:
                    ignored_existing += 1
                    continue

                if table_name == "discovery_blacklist_keywords":
                    cursor = conn.execute(
                        """
                        INSERT INTO discovery_blacklist_keywords (
                            keyword, normalized_keyword, group_name, enabled, record_status,
                            source_type, source_ref, search_behavior, score_behavior,
                            notes, created_at, updated_at
                        ) VALUES (
                            :keyword, :normalized_keyword, :group_name, :enabled, :record_status,
                            :source_type, :source_ref, :search_behavior, :score_behavior,
                            :notes, :created_at, :updated_at
                        )
                        """,
                        payload,
                    )
                else:
                    cursor = conn.execute(
                        """
                        INSERT INTO discovery_seed_keywords (
                            keyword, normalized_keyword, group_name, enabled, record_status,
                            source_type, source_ref, notes, created_at, updated_at
                        ) VALUES (
                            :keyword, :normalized_keyword, :group_name, :enabled, :record_status,
                            :source_type, :source_ref, :notes, :created_at, :updated_at
                        )
                        """,
                        payload,
                    )
                created_ids.append(int(cursor.lastrowid))

            conn.commit()
            created_rows = [
                conn.execute(f"SELECT * FROM {table_name} WHERE id = ?", (record_id,)).fetchone()
                for record_id in created_ids
            ]

        return {
            "created_count": len(created_rows),
            "ignored_existing_count": ignored_existing,
            "ignored_empty_count": ignored_empty,
            "ignored_duplicate_count": ignored_duplicate,
            "records": [_row_to_keyword(row, model_cls) for row in created_rows if row is not None],
        }

    def _export_keywords(
        self,
        table_name: str,
        *,
        group_name: str | None,
        enabled: bool | None,
    ) -> str:
        clauses: list[str] = []
        params: list[Any] = []

        if group_name is not None:
            clauses.append("group_name = ?")
            params.append(group_name)

        if enabled is not None:
            clauses.append("enabled = ?")
            params.append(_bool_to_int(enabled))

        sql = f"SELECT keyword FROM {table_name}"
        if clauses:
            sql += " WHERE " + " AND ".join(clauses)
        sql += " ORDER BY id ASC"

        with self._connect() as conn:
            rows = conn.execute(sql, tuple(params)).fetchall()
        return "\n".join(str(row["keyword"]) for row in rows)

    def _delete_generic(self, table_name: str, record_id: int) -> bool:
        with self._connect() as conn:
            cursor = conn.execute(f"DELETE FROM {table_name} WHERE id = ?", (record_id,))
            conn.commit()
        return cursor.rowcount > 0


def _row_to_job(row) -> DiscoveryJob:
    return DiscoveryJob(
        id=row["id"],
        job_id=row["job_id"],
        job_name=row["job_name"],
        group_name=row["group_name"],
        status=row["status"],
        seed_count=row["seed_count"],
        candidate_count=row["candidate_count"],
        seller_count=row["seller_count"],
        runtime_summary=normalize_runtime_summary(_load_json(row["runtime_summary_json"], {})),
        config_snapshot=_load_json(row["config_snapshot_json"], {}),
        config_overrides_snapshot=_load_json(row["config_overrides_snapshot_json"], {}),
        seed_keywords_snapshot=_load_json(row["seed_keywords_snapshot_json"], []),
        error_message=row["error_message"],
        started_at=_parse_datetime(row["started_at"]),
        paused_at=_parse_datetime(row["paused_at"]),
        finished_at=_parse_datetime(row["finished_at"]),
        created_at=_parse_datetime(row["created_at"]),
        updated_at=_parse_datetime(row["updated_at"]),
    )


def _row_to_candidate(row) -> DiscoveryCandidateItem:
    return DiscoveryCandidateItem(
        id=row["id"],
        job_id=row["job_id"],
        group_name=row["group_name"],
        record_status=row["record_status"],
        source_type=row["source_type"],
        source_keyword=row["source_keyword"],
        source_seller_id=row["source_seller_id"],
        item_id=row["item_id"],
        seller_id=row["seller_id"],
        seller_nickname=row["seller_nickname"],
        title=row["title"],
        description=row["description"],
        price=row["price"],
        price_text=row["price_text"],
        wants_count=row["wants_count"],
        view_count=row["view_count"],
        seller_feedback_count=row["seller_feedback_count"],
        image_url=row["image_url"],
        item_url=row["item_url"],
        is_virtual=_int_to_bool(row["is_virtual"]),
        is_copyable=_int_to_bool(row["is_copyable"]),
        has_demand=_int_to_bool(row["has_demand"]),
        price_pass=_int_to_bool(row["price_pass"]),
        hard_filter_reason=row["hard_filter_reason"],
        score_total=row["score_total"],
        score_breakdown=_sanitize_candidate_score_breakdown(row["score_breakdown_json"]),
        summary=row["summary"],
        reason_payload=_sanitize_candidate_reason_payload(row["reason_payload_json"]),
        raw_payload=_load_json(row["raw_payload_json"], {}),
        created_at=_parse_datetime(row["created_at"]),
        updated_at=_parse_datetime(row["updated_at"]),
    )


def _row_to_seller(row) -> DiscoveryCandidateSeller:
    return DiscoveryCandidateSeller(
        id=row["id"],
        job_id=row["job_id"],
        group_name=row["group_name"],
        record_status=row["record_status"],
        seller_id=row["seller_id"],
        seller_nickname=row["seller_nickname"],
        seller_url=row["seller_url"],
        source_item_id=row["source_item_id"],
        candidate_item_count=row["candidate_item_count"],
        virtual_item_count=row["virtual_item_count"],
        feedback_count=row["feedback_count"],
        average_candidate_score=row["average_candidate_score"],
        score_total=row["score_total"],
        score_breakdown=_load_json(row["score_breakdown_json"], {}),
        summary=row["summary"],
        theme_summary=row["theme_summary"],
        raw_payload=_load_json(row["raw_payload_json"], {}),
        created_at=_parse_datetime(row["created_at"]),
        updated_at=_parse_datetime(row["updated_at"]),
    )


def _row_to_keyword(row, model_cls):
    payload = {
        "id": row["id"],
        "keyword": row["keyword"],
        "normalized_keyword": row["normalized_keyword"],
        "group_name": row["group_name"],
        "enabled": bool(row["enabled"]),
        "record_status": row["record_status"],
        "source_type": row["source_type"],
        "source_ref": row["source_ref"],
        "notes": row["notes"],
        "created_at": _parse_datetime(row["created_at"]),
        "updated_at": _parse_datetime(row["updated_at"]),
    }
    keys = set(row.keys())
    if "search_behavior" in keys:
        payload["search_behavior"] = row["search_behavior"]
    if "score_behavior" in keys:
        payload["score_behavior"] = row["score_behavior"]
    return model_cls(**payload)


def _row_to_pending_keyword(row) -> DiscoveryPendingKeyword:
    return DiscoveryPendingKeyword(
        id=row["id"],
        job_id=row["job_id"],
        keyword=row["keyword"],
        normalized_keyword=row["normalized_keyword"],
        group_name=row["group_name"],
        enabled=bool(row["enabled"]),
        record_status=row["record_status"],
        source_type=row["source_type"],
        source_ref=row["source_ref"],
        source_record_type=row["source_record_type"],
        source_record_id=row["source_record_id"],
        context_text=row["context_text"],
        notes=row["notes"],
        created_at=_parse_datetime(row["created_at"]),
        updated_at=_parse_datetime(row["updated_at"]),
    )
