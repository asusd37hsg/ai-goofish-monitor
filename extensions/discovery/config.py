"""
Discovery 配置模型与 config.json 读写。
"""
from __future__ import annotations

from copy import deepcopy
from math import floor

from pydantic import Field, model_validator

from extensions.discovery.models import DiscoveryBaseModel
from src.infrastructure.config.discovery_config_store import (
    load_discovery_config_payload,
    save_discovery_config_payload,
)

LEGACY_ITEM_WEIGHT_KEYS = ("wants", "virtual", "copyable", "demand")
LEGACY_ITEM_WEIGHT_REDISTRIBUTION = {
    "wants": 4,
    "virtual": 3,
    "copyable": 2,
    "demand": 1,
}
LEGACY_ITEM_DEFAULT_WEIGHTS = {
    "wants": 30,
    "virtual": 20,
    "copyable": 18,
    "demand": 15,
    "price": 7,
}
DEFAULT_ITEM_WEIGHTS = {
    "wants": 34,
    "virtual": 23,
    "copyable": 20,
    "demand": 16,
    "price": 7,
}


def _scale_score(value: object, factor: float) -> float:
    return round(float(value) * factor, 2)


def _distribute_legacy_weight(total: int) -> dict[str, int]:
    raw_values = {
        key: (float(total) * ratio / 10.0)
        for key, ratio in LEGACY_ITEM_WEIGHT_REDISTRIBUTION.items()
    }
    allocated = {key: floor(value) for key, value in raw_values.items()}
    remaining = max(0, int(total) - sum(allocated.values()))
    remainders = sorted(
        raw_values.items(),
        key=lambda item: (item[1] - floor(item[1]), LEGACY_ITEM_WEIGHT_REDISTRIBUTION[item[0]]),
        reverse=True,
    )
    for key, _ in remainders[:remaining]:
        allocated[key] += 1
    return allocated


def _scale_level_mapping(levels: object, keys: tuple[str, ...], factor: float) -> None:
    if not isinstance(levels, dict):
        return
    for key in keys:
        if key not in levels:
            continue
        levels[key] = _scale_score(levels[key], factor)


def _scale_band_scores(bands: object, factor: float) -> None:
    if not isinstance(bands, list):
        return
    for band in bands:
        if not isinstance(band, dict) or "score" not in band:
            continue
        band["score"] = _scale_score(band["score"], factor)


class DiscoveryThresholds(DiscoveryBaseModel):
    candidate_item_score_min: int = Field(default=75, ge=0, le=100)
    candidate_seller_score_min: int = Field(default=80, ge=0, le=100)
    seller_mining_source_score_min: int = Field(default=90, ge=0, le=100)
    min_price: float = Field(default=2.0, ge=0)
    min_wants: int = Field(default=30, ge=0)
    min_views: int = Field(default=500, ge=0)
    min_seller_feedback_count: int = Field(default=2, ge=0)


class DiscoveryItemScoreWeights(DiscoveryBaseModel):
    wants: int = Field(default=34, ge=0, le=100)
    virtual: int = Field(default=23, ge=0, le=100)
    copyable: int = Field(default=20, ge=0, le=100)
    demand: int = Field(default=16, ge=0, le=100)
    price: int = Field(default=7, ge=0, le=100)


class DiscoverySellerScoreWeights(DiscoveryBaseModel):
    candidate_count: int = Field(default=40, ge=0, le=100)
    average_score: int = Field(default=30, ge=0, le=100)
    virtual_inventory: int = Field(default=20, ge=0, le=100)
    feedback_count: int = Field(default=10, ge=0, le=100)


class DiscoveryScoreWeights(DiscoveryBaseModel):
    item: DiscoveryItemScoreWeights = Field(default_factory=DiscoveryItemScoreWeights)
    seller: DiscoverySellerScoreWeights = Field(default_factory=DiscoverySellerScoreWeights)


class DiscoveryScoreBand(DiscoveryBaseModel):
    min: float | None = None
    max: float | None = None
    score: float = Field(ge=0, le=100)

    @model_validator(mode="after")
    def validate_band(self):
        if self.min is None and self.max is None:
            raise ValueError("score band must define min and/or max.")
        if self.min is not None and self.max is not None and self.min > self.max:
            raise ValueError("score band min cannot be greater than max.")
        return self


class DiscoveryVirtualLevelScores(DiscoveryBaseModel):
    clear: float = Field(default=23.0, ge=0, le=100)
    probable: float = Field(default=13.8, ge=0, le=100)
    no: float = Field(default=0.0, ge=0, le=100)


class DiscoveryCopyableLevelScores(DiscoveryBaseModel):
    full: float = Field(default=20.0, ge=0, le=100)
    partial: float = Field(default=10.0, ge=0, le=100)
    no: float = Field(default=0.0, ge=0, le=100)


class DiscoveryItemLevelScores(DiscoveryBaseModel):
    virtual: DiscoveryVirtualLevelScores = Field(default_factory=DiscoveryVirtualLevelScores)
    copyable: DiscoveryCopyableLevelScores = Field(default_factory=DiscoveryCopyableLevelScores)


class DiscoveryScoreLevels(DiscoveryBaseModel):
    item: DiscoveryItemLevelScores = Field(default_factory=DiscoveryItemLevelScores)


def _default_item_wants_bands() -> list[DiscoveryScoreBand]:
    return [
        DiscoveryScoreBand(min=30, max=49, score=11.33),
        DiscoveryScoreBand(min=50, max=99, score=20.4),
        DiscoveryScoreBand(min=100, max=199, score=27.2),
        DiscoveryScoreBand(min=200, score=34.0),
    ]


def _default_item_views_bands() -> list[DiscoveryScoreBand]:
    return [
        DiscoveryScoreBand(min=500, max=999, score=6.4),
        DiscoveryScoreBand(min=1000, max=4999, score=10.67),
        DiscoveryScoreBand(min=5000, score=16.0),
    ]


def _default_item_price_bands() -> list[DiscoveryScoreBand]:
    return [
        DiscoveryScoreBand(min=2.01, max=4.99, score=2),
        DiscoveryScoreBand(min=5, max=9.99, score=5),
        DiscoveryScoreBand(min=10, max=30, score=7),
        DiscoveryScoreBand(min=30.01, max=50, score=5),
        DiscoveryScoreBand(min=50.01, score=3),
    ]


def _default_seller_candidate_count_bands() -> list[DiscoveryScoreBand]:
    return [
        DiscoveryScoreBand(min=1, max=1, score=10),
        DiscoveryScoreBand(min=2, max=2, score=22),
        DiscoveryScoreBand(min=3, max=3, score=32),
        DiscoveryScoreBand(min=4, score=40),
    ]


def _default_seller_average_score_bands() -> list[DiscoveryScoreBand]:
    return [
        DiscoveryScoreBand(min=80, max=84.99, score=10),
        DiscoveryScoreBand(min=85, max=89.99, score=18),
        DiscoveryScoreBand(min=90, max=94.99, score=25),
        DiscoveryScoreBand(min=95, score=30),
    ]


def _default_seller_virtual_inventory_share_bands() -> list[DiscoveryScoreBand]:
    return [
        DiscoveryScoreBand(min=30, max=49.99, score=8),
        DiscoveryScoreBand(min=50, max=69.99, score=14),
        DiscoveryScoreBand(min=70, score=20),
    ]


def _default_seller_feedback_bands() -> list[DiscoveryScoreBand]:
    return [
        DiscoveryScoreBand(min=2, max=9, score=4),
        DiscoveryScoreBand(min=10, max=49, score=7),
        DiscoveryScoreBand(min=50, score=10),
    ]


class DiscoveryItemScoreBands(DiscoveryBaseModel):
    wants: list[DiscoveryScoreBand] = Field(default_factory=_default_item_wants_bands)
    views: list[DiscoveryScoreBand] = Field(default_factory=_default_item_views_bands)
    price: list[DiscoveryScoreBand] = Field(default_factory=_default_item_price_bands)


class DiscoverySellerScoreBands(DiscoveryBaseModel):
    candidate_count: list[DiscoveryScoreBand] = Field(default_factory=_default_seller_candidate_count_bands)
    average_score: list[DiscoveryScoreBand] = Field(default_factory=_default_seller_average_score_bands)
    virtual_inventory_share: list[DiscoveryScoreBand] = Field(
        default_factory=_default_seller_virtual_inventory_share_bands
    )
    feedback_count: list[DiscoveryScoreBand] = Field(default_factory=_default_seller_feedback_bands)


class DiscoveryScoreBands(DiscoveryBaseModel):
    item: DiscoveryItemScoreBands = Field(default_factory=DiscoveryItemScoreBands)
    seller: DiscoverySellerScoreBands = Field(default_factory=DiscoverySellerScoreBands)


class DiscoveryLimits(DiscoveryBaseModel):
    pages_per_seed: int = Field(default=1, ge=1)
    max_candidates_per_seed: int = Field(default=100, ge=1)
    max_seller_items_to_scan: int = Field(default=50, ge=1)
    extracted_keywords_per_item: int = Field(default=3, ge=1)


class DiscoveryGroupSettings(DiscoveryBaseModel):
    seed_keyword_group_name: str = "默认种子"
    blacklist_keyword_group_name: str = "默认排除词"
    pending_keyword_group_name: str = "待审核关键词"
    job_group_name_prefix: str = "discovery"


class DiscoveryCrawlerSettings(DiscoveryBaseModel):
    warmup_homepage: bool = True
    anti_detection_enabled: bool = True
    risk_guard_enabled: bool = True
    use_payload_has_next_page: bool = True
    search_entry_delay_min: float = Field(default=1.0, ge=0)
    search_entry_delay_max: float = Field(default=2.0, ge=0)
    page_turn_delay_min: float = Field(default=2.0, ge=0)
    page_turn_delay_max: float = Field(default=5.0, ge=0)
    detail_entry_delay_min: float = Field(default=2.0, ge=0)
    detail_entry_delay_max: float = Field(default=4.0, ge=0)

    @model_validator(mode="after")
    def validate_delay_ranges(self):
        if self.search_entry_delay_min > self.search_entry_delay_max:
            raise ValueError("search_entry_delay_min cannot exceed search_entry_delay_max")
        if self.page_turn_delay_min > self.page_turn_delay_max:
            raise ValueError("page_turn_delay_min cannot exceed page_turn_delay_max")
        if self.detail_entry_delay_min > self.detail_entry_delay_max:
            raise ValueError("detail_entry_delay_min cannot exceed detail_entry_delay_max")
        return self


class DiscoveryRotationSettings(DiscoveryBaseModel):
    account_enabled: bool = False
    account_mode: str = "per_task"
    account_state_dir: str = "state"
    account_retry_limit: int = Field(default=2, ge=1)
    account_blacklist_ttl_sec: int = Field(default=300, ge=0)
    proxy_enabled: bool = False
    proxy_mode: str = "per_task"
    proxy_pool: str = ""
    proxy_retry_limit: int = Field(default=2, ge=1)
    proxy_blacklist_ttl_sec: int = Field(default=300, ge=0)


class DiscoveryAISettings(DiscoveryBaseModel):
    max_retries: int = Field(default=3, ge=1, le=10)
    retry_backoff_ms: int = Field(default=800, ge=0, le=60000)
    max_consecutive_failures: int = Field(default=8, ge=1)
    max_failure_rate_percent: int = Field(default=35, ge=1, le=100)
    allow_summary_repair: bool = True
    warning_error_message_max_items: int = Field(default=5, ge=1, le=50)


class DiscoveryConfig(DiscoveryBaseModel):
    enabled: bool = True
    thresholds: DiscoveryThresholds = Field(default_factory=DiscoveryThresholds)
    weights: DiscoveryScoreWeights = Field(default_factory=DiscoveryScoreWeights)
    levels: DiscoveryScoreLevels = Field(default_factory=DiscoveryScoreLevels)
    bands: DiscoveryScoreBands = Field(default_factory=DiscoveryScoreBands)
    limits: DiscoveryLimits = Field(default_factory=DiscoveryLimits)
    groups: DiscoveryGroupSettings = Field(default_factory=DiscoveryGroupSettings)
    crawler: DiscoveryCrawlerSettings = Field(default_factory=DiscoveryCrawlerSettings)
    rotation: DiscoveryRotationSettings = Field(default_factory=DiscoveryRotationSettings)
    ai: DiscoveryAISettings = Field(default_factory=DiscoveryAISettings)

    @model_validator(mode="before")
    @classmethod
    def migrate_legacy_item_scoring(cls, value):
        if not isinstance(value, dict):
            return value

        payload = deepcopy(value)
        weights = payload.get("weights")
        item_weights = weights.get("item") if isinstance(weights, dict) else None
        if not isinstance(item_weights, dict) or "seller_specialization" not in item_weights:
            return payload

        legacy_seller_weight = int(item_weights.pop("seller_specialization") or 0)
        redistributed = _distribute_legacy_weight(legacy_seller_weight)
        old_weights = {
            key: int(item_weights.get(key, LEGACY_ITEM_DEFAULT_WEIGHTS[key]))
            for key in DEFAULT_ITEM_WEIGHTS
        }
        new_weights = {
            **old_weights,
            **{
                key: old_weights[key] + redistributed.get(key, 0)
                for key in LEGACY_ITEM_WEIGHT_KEYS
            },
        }
        item_weights.update(new_weights)

        factors = {
            key: (float(new_weights[key]) / float(old_weights[key])) if old_weights[key] else 1.0
            for key in LEGACY_ITEM_WEIGHT_KEYS
        }

        levels = payload.get("levels")
        item_levels = levels.get("item") if isinstance(levels, dict) else None
        if isinstance(item_levels, dict):
            item_levels.pop("seller_specialization", None)
            _scale_level_mapping(item_levels.get("virtual"), ("clear", "probable"), factors["virtual"])
            _scale_level_mapping(item_levels.get("copyable"), ("full", "partial"), factors["copyable"])

        bands = payload.get("bands")
        item_bands = bands.get("item") if isinstance(bands, dict) else None
        if isinstance(item_bands, dict):
            _scale_band_scores(item_bands.get("wants"), factors["wants"])
            _scale_band_scores(item_bands.get("views"), factors["demand"])

        return payload


def load_discovery_config(config_file: str = "config.json") -> DiscoveryConfig:
    payload = load_discovery_config_payload(config_file)
    if payload is None:
        return DiscoveryConfig()
    return DiscoveryConfig(**payload)


def save_discovery_config(
    config: DiscoveryConfig,
    config_file: str = "config.json",
) -> None:
    save_discovery_config_payload(
        config.model_dump(mode="json"),
        config_file=config_file,
    )
