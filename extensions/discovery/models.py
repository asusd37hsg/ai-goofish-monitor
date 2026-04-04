"""
Discovery 核心领域模型。
"""
from __future__ import annotations

from datetime import datetime, timezone
from enum import Enum
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from extensions.discovery.runtime_summary import new_runtime_summary


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def normalize_keyword_text(value: str | None) -> str:
    return " ".join(str(value or "").strip().split()).lower()


class DiscoveryJobStatus(str, Enum):
    QUEUED = "queued"
    RUNNING = "running"
    PAUSED = "paused"
    COMPLETED = "completed"
    FAILED = "failed"


class DiscoveryRecordStatus(str, Enum):
    PENDING = "pending"
    APPROVED = "approved"
    REJECTED = "rejected"
    DELETED = "deleted"
    IMPORTED = "imported"


class DiscoveryCandidateSource(str, Enum):
    SEED_SEARCH = "seed_search"
    SELLER_EXPANSION = "seller_expansion"


class DiscoveryKeywordSource(str, Enum):
    MANUAL = "manual"
    ITEM = "item"
    SELLER = "seller"
    IMPORT = "import"


class DiscoveryBlacklistSearchBehavior(str, Enum):
    EXCLUDE = "exclude"
    DEPRIORITIZE = "deprioritize"


class DiscoveryBlacklistScoreBehavior(str, Enum):
    REJECT = "reject"
    PENALIZE = "penalize"


class DiscoveryBaseModel(BaseModel):
    model_config = ConfigDict(use_enum_values=True, extra="ignore")


class DiscoveryJob(DiscoveryBaseModel):
    id: int | None = None
    job_id: str
    job_name: str
    group_name: str | None = None
    status: DiscoveryJobStatus = DiscoveryJobStatus.QUEUED
    seed_count: int = Field(default=0, ge=0)
    candidate_count: int = Field(default=0, ge=0)
    seller_count: int = Field(default=0, ge=0)
    runtime_summary: dict[str, Any] = Field(default_factory=new_runtime_summary)
    config_snapshot: dict[str, Any] = Field(default_factory=dict)
    config_overrides_snapshot: dict[str, Any] = Field(default_factory=dict)
    seed_keywords_snapshot: list[str] = Field(default_factory=list)
    error_message: str | None = None
    started_at: datetime | None = None
    paused_at: datetime | None = None
    finished_at: datetime | None = None
    created_at: datetime = Field(default_factory=utc_now)
    updated_at: datetime = Field(default_factory=utc_now)

    @model_validator(mode="after")
    def fill_default_group(self):
        if not self.group_name:
            self.group_name = self.job_name
        return self

    def can_transition_to(self, next_status: DiscoveryJobStatus) -> bool:
        current_status = DiscoveryJobStatus(self.status)
        target_status = DiscoveryJobStatus(next_status)
        allowed = {
            DiscoveryJobStatus.QUEUED: {
                DiscoveryJobStatus.RUNNING,
                DiscoveryJobStatus.FAILED,
            },
            DiscoveryJobStatus.RUNNING: {
                DiscoveryJobStatus.PAUSED,
                DiscoveryJobStatus.COMPLETED,
                DiscoveryJobStatus.FAILED,
            },
            DiscoveryJobStatus.PAUSED: {
                DiscoveryJobStatus.RUNNING,
                DiscoveryJobStatus.FAILED,
            },
            DiscoveryJobStatus.COMPLETED: set(),
            DiscoveryJobStatus.FAILED: set(),
        }
        return target_status in allowed[current_status]

    def transition_to(
        self,
        next_status: DiscoveryJobStatus,
        *,
        error_message: str | None = None,
    ) -> "DiscoveryJob":
        current_status = DiscoveryJobStatus(self.status)
        target_status = DiscoveryJobStatus(next_status)
        if target_status not in {
            DiscoveryJobStatus.RUNNING,
            DiscoveryJobStatus.PAUSED,
            DiscoveryJobStatus.COMPLETED,
            DiscoveryJobStatus.FAILED,
        }:
            raise ValueError(f"Unsupported next status: {target_status}")
        if not self.can_transition_to(target_status):
            raise ValueError(f"Job status cannot transition from {current_status} to {target_status}.")

        now = utc_now()
        updates: dict[str, Any] = {
            "status": target_status,
            "updated_at": now,
        }
        if error_message is not None:
            updates["error_message"] = error_message
        if target_status == DiscoveryJobStatus.RUNNING and self.started_at is None:
            updates["started_at"] = now
        if target_status == DiscoveryJobStatus.PAUSED:
            updates["paused_at"] = now
        if target_status in {DiscoveryJobStatus.COMPLETED, DiscoveryJobStatus.FAILED}:
            updates["finished_at"] = now
        return self.model_copy(update=updates)


class DiscoveryCandidateItem(DiscoveryBaseModel):
    id: int | None = None
    job_id: str
    group_name: str
    record_status: DiscoveryRecordStatus = DiscoveryRecordStatus.PENDING
    source_type: DiscoveryCandidateSource = DiscoveryCandidateSource.SEED_SEARCH
    source_keyword: str | None = None
    source_seller_id: str | None = None
    item_id: str | None = None
    seller_id: str | None = None
    seller_nickname: str | None = None
    title: str
    description: str | None = None
    price: float | None = None
    price_text: str | None = None
    wants_count: int | None = Field(default=None, ge=0)
    view_count: int | None = Field(default=None, ge=0)
    seller_feedback_count: int | None = Field(default=None, ge=0)
    image_url: str | None = None
    item_url: str | None = None
    is_virtual: bool | None = None
    is_copyable: bool | None = None
    has_demand: bool | None = None
    price_pass: bool | None = None
    hard_filter_reason: str | None = None
    score_total: float | None = Field(default=None, ge=0, le=100)
    score_breakdown: dict[str, float] = Field(default_factory=dict)
    summary: str | None = None
    reason_payload: dict[str, Any] = Field(default_factory=dict)
    raw_payload: dict[str, Any] = Field(default_factory=dict)
    created_at: datetime = Field(default_factory=utc_now)
    updated_at: datetime = Field(default_factory=utc_now)


class DiscoveryCandidateSeller(DiscoveryBaseModel):
    id: int | None = None
    job_id: str
    group_name: str
    record_status: DiscoveryRecordStatus = DiscoveryRecordStatus.PENDING
    seller_id: str
    seller_nickname: str | None = None
    seller_url: str | None = None
    source_item_id: str | None = None
    candidate_item_count: int = Field(default=0, ge=0)
    virtual_item_count: int = Field(default=0, ge=0)
    feedback_count: int = Field(default=0, ge=0)
    average_candidate_score: float | None = Field(default=None, ge=0, le=100)
    score_total: float | None = Field(default=None, ge=0, le=100)
    score_breakdown: dict[str, float] = Field(default_factory=dict)
    summary: str | None = None
    theme_summary: str | None = None
    raw_payload: dict[str, Any] = Field(default_factory=dict)
    created_at: datetime = Field(default_factory=utc_now)
    updated_at: datetime = Field(default_factory=utc_now)


class DiscoveryKeywordRecord(DiscoveryBaseModel):
    id: int | None = None
    keyword: str
    normalized_keyword: str | None = None
    group_name: str
    enabled: bool = True
    record_status: DiscoveryRecordStatus = DiscoveryRecordStatus.APPROVED
    source_type: DiscoveryKeywordSource = DiscoveryKeywordSource.MANUAL
    source_ref: str | None = None
    notes: str | None = None
    created_at: datetime = Field(default_factory=utc_now)
    updated_at: datetime = Field(default_factory=utc_now)

    @field_validator("keyword")
    @classmethod
    def validate_keyword_not_blank(cls, value: str) -> str:
        text = " ".join(str(value or "").strip().split())
        if not text:
            raise ValueError("keyword cannot be empty.")
        return text

    @field_validator("group_name")
    @classmethod
    def validate_group_name_not_blank(cls, value: str) -> str:
        text = " ".join(str(value or "").strip().split())
        if not text:
            raise ValueError("group_name cannot be empty.")
        return text

    @model_validator(mode="after")
    def fill_normalized_keyword(self):
        if not self.normalized_keyword:
            self.normalized_keyword = normalize_keyword_text(self.keyword)
        return self


class DiscoverySeedKeyword(DiscoveryKeywordRecord):
    pass


class DiscoveryBlacklistKeyword(DiscoveryKeywordRecord):
    search_behavior: DiscoveryBlacklistSearchBehavior = DiscoveryBlacklistSearchBehavior.EXCLUDE
    score_behavior: DiscoveryBlacklistScoreBehavior = DiscoveryBlacklistScoreBehavior.REJECT


class DiscoveryPendingKeyword(DiscoveryKeywordRecord):
    job_id: str | None = None
    source_record_type: str | None = None
    source_record_id: int | None = None
    context_text: str | None = None
    record_status: DiscoveryRecordStatus = DiscoveryRecordStatus.PENDING
