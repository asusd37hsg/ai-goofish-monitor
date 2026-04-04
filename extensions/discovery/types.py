"""Discovery execution DTOs and ports."""
from __future__ import annotations

from enum import Enum
from typing import Any, AsyncIterator, Protocol

from pydantic import Field, field_validator

from extensions.discovery.models import (
    DiscoveryBaseModel,
    DiscoveryBlacklistKeyword,
    DiscoveryCandidateSource,
    normalize_keyword_text,
)


class DiscoveryStage1Decision(str, Enum):
    REJECT = "reject"
    NEED_DETAIL = "need_detail"
    NEED_AI_FALLBACK = "need_ai_fallback"


class DiscoveryVirtualLevel(str, Enum):
    CLEAR = "clear"
    PROBABLE = "probable"
    NO = "no"


class DiscoveryCopyableLevel(str, Enum):
    FULL = "full"
    PARTIAL = "partial"
    NO = "no"


class DiscoveryAIEvidence(DiscoveryBaseModel):
    virtual: str
    copyable: str


class DiscoverySearchItem(DiscoveryBaseModel):
    source_type: DiscoveryCandidateSource = DiscoveryCandidateSource.SEED_SEARCH
    source_keyword: str
    page_index: int = Field(ge=1)
    item_id: str | None = None
    title: str
    price: float | None = None
    price_text: str | None = None
    wants_count: int | None = Field(default=None, ge=0)
    seller_nickname: str | None = None
    item_url: str | None = None
    image_url: str | None = None
    raw_payload: dict[str, Any] = Field(default_factory=dict)

    @field_validator("title")
    @classmethod
    def validate_title(cls, value: str) -> str:
        text = " ".join(str(value or "").split())
        if not text:
            raise ValueError("title cannot be empty")
        return text


class DiscoverySearchPage(DiscoveryBaseModel):
    source_keyword: str
    page_index: int = Field(ge=1)
    items: list[DiscoverySearchItem] = Field(default_factory=list)
    raw_payload: dict[str, Any] = Field(default_factory=dict)


class DiscoveryItemDetail(DiscoveryBaseModel):
    item_id: str | None = None
    title: str
    description: str | None = None
    seller_id: str | None = None
    seller_nickname: str | None = None
    wants_count: int | None = Field(default=None, ge=0)
    view_count: int | None = Field(default=None, ge=0)
    seller_feedback_count: int | None = Field(default=None, ge=0)
    image_url: str | None = None
    image_urls: list[str] = Field(default_factory=list)
    item_url: str | None = None
    raw_payload: dict[str, Any] = Field(default_factory=dict)


class DiscoverySellerItem(DiscoveryBaseModel):
    item_id: str | None = None
    title: str
    price: float | None = None
    price_text: str | None = None
    status: str | None = None
    image_url: str | None = None
    item_url: str | None = None
    raw_payload: dict[str, Any] = Field(default_factory=dict)


class DiscoverySellerProfile(DiscoveryBaseModel):
    seller_id: str
    seller_nickname: str | None = None
    seller_url: str | None = None
    feedback_count: int = Field(default=0, ge=0)
    introduction: str | None = None
    items: list[DiscoverySellerItem] = Field(default_factory=list)
    ratings: list[dict[str, Any]] = Field(default_factory=list)
    raw_payload: dict[str, Any] = Field(default_factory=dict)


class DiscoveryBlacklistMatch(DiscoveryBaseModel):
    keyword_id: int | None = None
    keyword: str
    normalized_keyword: str
    search_behavior: str
    score_behavior: str
    matched_text: str

    @classmethod
    def from_keyword(cls, keyword: DiscoveryBlacklistKeyword, matched_text: str) -> "DiscoveryBlacklistMatch":
        return cls(
            keyword_id=keyword.id,
            keyword=keyword.keyword,
            normalized_keyword=keyword.normalized_keyword or normalize_keyword_text(keyword.keyword),
            search_behavior=keyword.search_behavior,
            score_behavior=keyword.score_behavior,
            matched_text=matched_text,
        )


class DiscoveryStage1Result(DiscoveryBaseModel):
    decision: DiscoveryStage1Decision
    reject_reason: str | None = None
    matched_positive_terms: list[str] = Field(default_factory=list)
    matched_negative_terms: list[str] = Field(default_factory=list)
    blacklist_matches: list[DiscoveryBlacklistMatch] = Field(default_factory=list)


class DiscoveryAIResult(DiscoveryBaseModel):
    virtual_level: DiscoveryVirtualLevel
    copyable_level: DiscoveryCopyableLevel
    evidence: DiscoveryAIEvidence
    summary: str
    hard_filter_reason: str | None = None
    meta: dict[str, Any] = Field(default_factory=dict)

    @property
    def is_virtual(self) -> bool:
        return str(self.virtual_level) != DiscoveryVirtualLevel.NO.value

    @property
    def is_copyable(self) -> bool:
        return str(self.copyable_level) != DiscoveryCopyableLevel.NO.value


class DiscoveryScoreResult(DiscoveryBaseModel):
    accepted: bool
    rejected_reason: str | None = None
    price_pass: bool
    score_total: float = Field(ge=0, le=100)
    score_breakdown: dict[str, float] = Field(default_factory=dict)
    summary: str
    hard_filter_reason: str | None = None
    is_virtual: bool | None = None
    is_copyable: bool | None = None
    has_demand: bool | None = None
    reason_payload: dict[str, Any] = Field(default_factory=dict)


class DiscoverySellerScoreResult(DiscoveryBaseModel):
    accepted: bool
    score_total: float = Field(ge=0, le=100)
    score_breakdown: dict[str, float] = Field(default_factory=dict)
    summary: str
    theme_summary: str | None = None
    feedback_count: int = Field(default=0, ge=0)
    candidate_item_count: int = Field(default=0, ge=0)
    virtual_item_count: int = Field(default=0, ge=0)
    average_candidate_score: float | None = Field(default=None, ge=0, le=100)
    raw_payload: dict[str, Any] = Field(default_factory=dict)


class DiscoveryCrawlerPort(Protocol):
    def startup_precheck(self) -> None:
        ...

    async def open(self) -> None:
        ...

    async def close(self) -> None:
        ...

    def iter_search_pages(self, *, keyword: str, max_pages: int) -> AsyncIterator[DiscoverySearchPage]:
        ...

    async def fetch_item_detail(self, item: DiscoverySearchItem) -> DiscoveryItemDetail:
        ...

    async def fetch_seller_profile(self, *, seller_id: str) -> DiscoverySellerProfile:
        ...


class DiscoveryAIBridgePort(Protocol):
    async def evaluate_item(
        self,
        *,
        search_item: DiscoverySearchItem,
        item_detail: DiscoveryItemDetail,
        stage1_result: DiscoveryStage1Result,
    ) -> DiscoveryAIResult:
        ...
