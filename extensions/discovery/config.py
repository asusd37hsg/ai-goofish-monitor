"""
Discovery 配置模型与 config.json 读写。
"""
from __future__ import annotations

from copy import deepcopy
from math import floor
from typing import Literal

from pydantic import Field, model_validator

from extensions.discovery.models import DiscoveryBaseModel
from src.infrastructure.config.discovery_config_store import (
    load_discovery_config_payload,
    save_discovery_config_payload,
)

SCORE_TABLE_MODE_PERCENT = "percent"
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
    "wants": 32,
    "virtual": 18,
    "copyable": 18,
    "demand": 14,
    "price": 18,
}
DEFAULT_SELLER_WEIGHTS = {
    "candidate_count": 40,
    "average_score": 30,
    "virtual_inventory": 20,
    "feedback_count": 10,
}
PREVIOUS_ITEM_WEIGHTS = {
    "wants": 34,
    "virtual": 23,
    "copyable": 20,
    "demand": 16,
    "price": 7,
}
PREVIOUS_SELLER_WEIGHTS = DEFAULT_SELLER_WEIGHTS.copy()
LEGACY_ITEM_VIRTUAL_LEVEL_VALUES = (23.0, 13.8, 0.0)
LEGACY_ITEM_COPYABLE_LEVEL_VALUES = (20.0, 10.0, 0.0)
CURRENT_ITEM_VIRTUAL_LEVEL_VALUES = (100.0, 60.0, 0.0)
CURRENT_ITEM_COPYABLE_LEVEL_VALUES = (100.0, 50.0, 0.0)
LEGACY_ITEM_WANTS_BAND_VALUES = (11.33, 20.4, 27.2, 34.0)
LEGACY_ITEM_VIEWS_BAND_VALUES = (6.4, 10.67, 16.0)
CURRENT_ITEM_WANTS_BAND_VALUES = (33.32, 60.0, 80.0, 100.0)
CURRENT_ITEM_VIEWS_BAND_VALUES = (40.0, 66.69, 100.0)
CURRENT_ITEM_PRICE_BAND_VALUES = (20.0, 60.0, 100.0, 70.0, 40.0)
LEGACY_ITEM_PRICE_BAND_VALUES = (2.0, 5.0, 7.0, 3.0)
LEGACY_SELLER_CANDIDATE_COUNT_BAND_VALUES = (10.0, 22.0, 32.0, 40.0)
LEGACY_SELLER_AVERAGE_SCORE_BAND_VALUES = (10.0, 18.0, 25.0, 30.0)
LEGACY_SELLER_VIRTUAL_SHARE_BAND_VALUES = (8.0, 14.0, 20.0)
LEGACY_SELLER_FEEDBACK_BAND_VALUES = (4.0, 7.0, 10.0)
CURRENT_SELLER_CANDIDATE_COUNT_BAND_VALUES = (25.0, 55.0, 80.0, 100.0)
CURRENT_SELLER_AVERAGE_SCORE_BAND_VALUES = (33.33, 60.0, 83.33, 100.0)
CURRENT_SELLER_VIRTUAL_SHARE_BAND_VALUES = (40.0, 70.0, 100.0)
CURRENT_SELLER_FEEDBACK_BAND_VALUES = (40.0, 70.0, 100.0)


def _score_percent(value: object, total: float) -> float:
    if total <= 0:
        return 0.0
    return round(min(100.0, max(0.0, float(value) / float(total) * 100.0)), 2)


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


def _scale_percent_scores(scores: object, total: float) -> None:
    if not isinstance(scores, dict):
        return
    for key, value in list(scores.items()):
        scores[key] = _score_percent(value, total)


def _scale_band_percent_scores(bands: object, total: float) -> None:
    if not isinstance(bands, list):
        return
    for band in bands:
        if not isinstance(band, dict) or "score" not in band:
            continue
        band["score"] = _score_percent(band["score"], total)


def _effective_item_weights(item_weights: object) -> dict[str, int]:
    if not isinstance(item_weights, dict):
        return dict(PREVIOUS_ITEM_WEIGHTS)
    return {
        key: int(item_weights.get(key, PREVIOUS_ITEM_WEIGHTS[key]))
        for key in PREVIOUS_ITEM_WEIGHTS
    }


def _effective_seller_weights(seller_weights: object) -> dict[str, int]:
    if not isinstance(seller_weights, dict):
        return dict(PREVIOUS_SELLER_WEIGHTS)
    return {
        key: int(seller_weights.get(key, PREVIOUS_SELLER_WEIGHTS[key]))
        for key in PREVIOUS_SELLER_WEIGHTS
    }


def _matches_weights(weights: object, expected: dict[str, int]) -> bool:
    if not isinstance(weights, dict):
        return False
    return all(int(weights.get(key, -1)) == int(value) for key, value in expected.items())


def _score_values(payload: object) -> list[float]:
    if isinstance(payload, dict):
        values: list[float] = []
        for value in payload.values():
            try:
                values.append(float(value))
            except (TypeError, ValueError):
                continue
        return values
    if isinstance(payload, list):
        values = []
        for item in payload:
            if not isinstance(item, dict) or "score" not in item:
                continue
            try:
                values.append(float(item["score"]))
            except (TypeError, ValueError):
                continue
        return values
    return []


def _looks_like_percent_scores(payload: object, absolute_total: float) -> bool:
    values = _score_values(payload)
    if not values:
        return False
    if absolute_total >= 100:
        return True
    return any(value > float(absolute_total) for value in values)


def _scores_match_known_set(payload: object, expected_values: tuple[float, ...], *, tolerance: float = 0.02) -> bool:
    values = _score_values(payload)
    if not values:
        return False
    for value in values:
        if not any(abs(value - expected) <= tolerance for expected in expected_values):
            return False
    return True


def _band_signature(payload: object) -> list[tuple[float | None, float | None, float]]:
    if not isinstance(payload, list):
        return []
    signature: list[tuple[float | None, float | None, float]] = []
    for item in payload:
        if not isinstance(item, dict) or "score" not in item:
            continue
        try:
            min_value = float(item["min"]) if item.get("min") is not None else None
            max_value = float(item["max"]) if item.get("max") is not None else None
            score_value = round(float(item["score"]), 2)
        except (TypeError, ValueError):
            continue
        signature.append((min_value, max_value, score_value))
    return signature


def _default_price_band_signature() -> list[tuple[float | None, float | None, float]]:
    return [
        (2.01, 9.99, 20.0),
        (10.0, 19.99, 60.0),
        (20.0, 49.99, 100.0),
        (50.0, 99.99, 70.0),
        (100.0, None, 40.0),
    ]


def _broken_all_hundred_price_band_signature() -> list[tuple[float | None, float | None, float]]:
    return [
        (2.01, 9.99, 100.0),
        (10.0, 19.99, 100.0),
        (20.0, 49.99, 100.0),
        (50.0, 99.99, 100.0),
        (100.0, None, 100.0),
    ]


def _default_price_band_payloads() -> list[dict[str, float | None]]:
    return [
        {"min": 2.01, "max": 9.99, "score": 20.0},
        {"min": 10.0, "max": 19.99, "score": 60.0},
        {"min": 20.0, "max": 49.99, "score": 100.0},
        {"min": 50.0, "max": 99.99, "score": 70.0},
        {"min": 100.0, "max": None, "score": 40.0},
    ]


def _repair_known_percent_payload_bugs(payload: dict[str, object]) -> dict[str, object]:
    repaired = deepcopy(payload)
    item_bands = repaired.get("bands", {}).get("item") if isinstance(repaired.get("bands"), dict) else None
    price_bands = item_bands.get("price") if isinstance(item_bands, dict) else None
    if _band_signature(price_bands) == _broken_all_hundred_price_band_signature():
        item_bands["price"] = _default_price_band_payloads()
    return repaired


def migrate_discovery_config_payload(payload: object) -> object:
    if not isinstance(payload, dict):
        return payload
    if payload.get("score_mode") == SCORE_TABLE_MODE_PERCENT:
        return _repair_known_percent_payload_bugs(payload)

    migrated = deepcopy(payload)
    weights = migrated.get("weights")
    if not isinstance(weights, dict):
        weights = {}
        migrated["weights"] = weights

    item_weights = weights.get("item")
    seller_weights = weights.get("seller")
    has_legacy_specialization = isinstance(item_weights, dict) and "seller_specialization" in item_weights
    if has_legacy_specialization:
        legacy_seller_weight = int(item_weights.pop("seller_specialization") or 0)
        redistributed = _distribute_legacy_weight(legacy_seller_weight)
        old_weights = {
            key: int(item_weights.get(key, LEGACY_ITEM_DEFAULT_WEIGHTS[key]))
            for key in DEFAULT_ITEM_WEIGHTS
        }
        item_weights.update(
            {
                **old_weights,
                **{
                    key: old_weights[key] + redistributed.get(key, 0)
                    for key in LEGACY_ITEM_WEIGHT_KEYS
                },
            }
        )

    source_item_weights = _effective_item_weights(item_weights)
    source_seller_weights = _effective_seller_weights(seller_weights)

    levels = migrated.get("levels")
    item_levels = levels.get("item") if isinstance(levels, dict) else None
    if isinstance(item_levels, dict):
        item_levels.pop("seller_specialization", None)
        if _scores_match_known_set(item_levels.get("virtual"), LEGACY_ITEM_VIRTUAL_LEVEL_VALUES):
            _scale_percent_scores(item_levels.get("virtual"), source_item_weights["virtual"])
        if _scores_match_known_set(item_levels.get("copyable"), LEGACY_ITEM_COPYABLE_LEVEL_VALUES):
            _scale_percent_scores(item_levels.get("copyable"), source_item_weights["copyable"])

    bands = migrated.get("bands")
    item_bands = bands.get("item") if isinstance(bands, dict) else None
    if isinstance(item_bands, dict):
        if _scores_match_known_set(item_bands.get("wants"), LEGACY_ITEM_WANTS_BAND_VALUES):
            _scale_band_percent_scores(item_bands.get("wants"), source_item_weights["wants"])
        if _scores_match_known_set(item_bands.get("views"), LEGACY_ITEM_VIEWS_BAND_VALUES):
            _scale_band_percent_scores(item_bands.get("views"), source_item_weights["demand"])
        if _scores_match_known_set(item_bands.get("price"), LEGACY_ITEM_PRICE_BAND_VALUES):
            _scale_band_percent_scores(item_bands.get("price"), source_item_weights["price"])

    seller_bands = bands.get("seller") if isinstance(bands, dict) else None
    if isinstance(seller_bands, dict):
        if _scores_match_known_set(seller_bands.get("candidate_count"), LEGACY_SELLER_CANDIDATE_COUNT_BAND_VALUES):
            _scale_band_percent_scores(seller_bands.get("candidate_count"), source_seller_weights["candidate_count"])
        if _scores_match_known_set(seller_bands.get("average_score"), LEGACY_SELLER_AVERAGE_SCORE_BAND_VALUES):
            _scale_band_percent_scores(seller_bands.get("average_score"), source_seller_weights["average_score"])
        if _scores_match_known_set(
            seller_bands.get("virtual_inventory_share"),
            LEGACY_SELLER_VIRTUAL_SHARE_BAND_VALUES,
        ):
            _scale_band_percent_scores(
                seller_bands.get("virtual_inventory_share"),
                source_seller_weights["virtual_inventory"],
            )
        if _scores_match_known_set(seller_bands.get("feedback_count"), LEGACY_SELLER_FEEDBACK_BAND_VALUES):
            _scale_band_percent_scores(seller_bands.get("feedback_count"), source_seller_weights["feedback_count"])

    if has_legacy_specialization or item_weights is None or _matches_weights(item_weights, PREVIOUS_ITEM_WEIGHTS):
        weights["item"] = dict(DEFAULT_ITEM_WEIGHTS)
    if seller_weights is None:
        weights["seller"] = dict(DEFAULT_SELLER_WEIGHTS)

    migrated["score_mode"] = SCORE_TABLE_MODE_PERCENT
    return migrated


class DiscoveryThresholds(DiscoveryBaseModel):
    candidate_item_score_min: int = Field(default=75, ge=0, le=100)
    candidate_seller_score_min: int = Field(default=80, ge=0, le=100)
    seller_mining_source_score_min: int = Field(default=90, ge=0, le=100)
    min_price: float = Field(default=2.0, ge=0)
    min_wants: int = Field(default=30, ge=0)
    min_views: int = Field(default=500, ge=0)
    min_seller_feedback_count: int = Field(default=2, ge=0)


class DiscoveryItemScoreWeights(DiscoveryBaseModel):
    wants: int = Field(default=32, ge=0, le=100)
    virtual: int = Field(default=18, ge=0, le=100)
    copyable: int = Field(default=18, ge=0, le=100)
    demand: int = Field(default=14, ge=0, le=100)
    price: int = Field(default=18, ge=0, le=100)

    @model_validator(mode="after")
    def validate_total(self):
        if {"wants", "virtual", "copyable", "demand", "price"} <= self.model_fields_set:
            total = sum(int(getattr(self, key)) for key in DEFAULT_ITEM_WEIGHTS)
            if total != 100:
                raise ValueError(f"item weights must sum to 100, got {total}")
        return self


class DiscoverySellerScoreWeights(DiscoveryBaseModel):
    candidate_count: int = Field(default=40, ge=0, le=100)
    average_score: int = Field(default=30, ge=0, le=100)
    virtual_inventory: int = Field(default=20, ge=0, le=100)
    feedback_count: int = Field(default=10, ge=0, le=100)

    @model_validator(mode="after")
    def validate_total(self):
        if {"candidate_count", "average_score", "virtual_inventory", "feedback_count"} <= self.model_fields_set:
            total = (
                int(self.candidate_count)
                + int(self.average_score)
                + int(self.virtual_inventory)
                + int(self.feedback_count)
            )
            if total != 100:
                raise ValueError(f"seller weights must sum to 100, got {total}")
        return self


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
    clear: float = Field(default=100.0, ge=0, le=100)
    probable: float = Field(default=60.0, ge=0, le=100)
    no: float = Field(default=0.0, ge=0, le=100)


class DiscoveryCopyableLevelScores(DiscoveryBaseModel):
    full: float = Field(default=100.0, ge=0, le=100)
    partial: float = Field(default=50.0, ge=0, le=100)
    no: float = Field(default=0.0, ge=0, le=100)


class DiscoveryItemLevelScores(DiscoveryBaseModel):
    virtual: DiscoveryVirtualLevelScores = Field(default_factory=DiscoveryVirtualLevelScores)
    copyable: DiscoveryCopyableLevelScores = Field(default_factory=DiscoveryCopyableLevelScores)


class DiscoveryScoreLevels(DiscoveryBaseModel):
    item: DiscoveryItemLevelScores = Field(default_factory=DiscoveryItemLevelScores)


def _default_item_wants_bands() -> list[DiscoveryScoreBand]:
    return [
        DiscoveryScoreBand(min=30, max=49, score=33.32),
        DiscoveryScoreBand(min=50, max=99, score=60.0),
        DiscoveryScoreBand(min=100, max=199, score=80.0),
        DiscoveryScoreBand(min=200, score=100.0),
    ]


def _default_item_views_bands() -> list[DiscoveryScoreBand]:
    return [
        DiscoveryScoreBand(min=500, max=999, score=40.0),
        DiscoveryScoreBand(min=1000, max=4999, score=66.69),
        DiscoveryScoreBand(min=5000, score=100.0),
    ]


def _default_item_price_bands() -> list[DiscoveryScoreBand]:
    return [
        DiscoveryScoreBand(min=2.01, max=9.99, score=20.0),
        DiscoveryScoreBand(min=10, max=19.99, score=60.0),
        DiscoveryScoreBand(min=20, max=49.99, score=100.0),
        DiscoveryScoreBand(min=50, max=99.99, score=70.0),
        DiscoveryScoreBand(min=100, score=40.0),
    ]


def _default_seller_candidate_count_bands() -> list[DiscoveryScoreBand]:
    return [
        DiscoveryScoreBand(min=1, max=1, score=25.0),
        DiscoveryScoreBand(min=2, max=2, score=55.0),
        DiscoveryScoreBand(min=3, max=3, score=80.0),
        DiscoveryScoreBand(min=4, score=100.0),
    ]


def _default_seller_average_score_bands() -> list[DiscoveryScoreBand]:
    return [
        DiscoveryScoreBand(min=80, max=84.99, score=33.33),
        DiscoveryScoreBand(min=85, max=89.99, score=60.0),
        DiscoveryScoreBand(min=90, max=94.99, score=83.33),
        DiscoveryScoreBand(min=95, score=100.0),
    ]


def _default_seller_virtual_inventory_share_bands() -> list[DiscoveryScoreBand]:
    return [
        DiscoveryScoreBand(min=30, max=49.99, score=40.0),
        DiscoveryScoreBand(min=50, max=69.99, score=70.0),
        DiscoveryScoreBand(min=70, score=100.0),
    ]


def _default_seller_feedback_bands() -> list[DiscoveryScoreBand]:
    return [
        DiscoveryScoreBand(min=2, max=9, score=40.0),
        DiscoveryScoreBand(min=10, max=49, score=70.0),
        DiscoveryScoreBand(min=50, score=100.0),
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
    min_attempts_for_failure_rate: int = Field(default=10, ge=1)
    max_failure_rate_percent: int = Field(default=35, ge=1, le=100)
    allow_summary_repair: bool = True
    warning_error_message_max_items: int = Field(default=5, ge=1, le=50)


class DiscoveryConfig(DiscoveryBaseModel):
    enabled: bool = True
    score_mode: Literal["percent"] = Field(default=SCORE_TABLE_MODE_PERCENT)
    thresholds: DiscoveryThresholds = Field(default_factory=DiscoveryThresholds)
    weights: DiscoveryScoreWeights = Field(default_factory=DiscoveryScoreWeights)
    levels: DiscoveryScoreLevels = Field(default_factory=DiscoveryScoreLevels)
    bands: DiscoveryScoreBands = Field(default_factory=DiscoveryScoreBands)
    limits: DiscoveryLimits = Field(default_factory=DiscoveryLimits)
    groups: DiscoveryGroupSettings = Field(default_factory=DiscoveryGroupSettings)
    crawler: DiscoveryCrawlerSettings = Field(default_factory=DiscoveryCrawlerSettings)
    rotation: DiscoveryRotationSettings = Field(default_factory=DiscoveryRotationSettings)
    ai: DiscoveryAISettings = Field(default_factory=DiscoveryAISettings)


def load_discovery_config(config_file: str = "config.json") -> DiscoveryConfig:
    payload = load_discovery_config_payload(config_file)
    if payload is None:
        return DiscoveryConfig()
    return DiscoveryConfig(**migrate_discovery_config_payload(payload))


def save_discovery_config(
    config: DiscoveryConfig,
    config_file: str = "config.json",
) -> None:
    save_discovery_config_payload(
        config.model_dump(mode="json"),
        config_file=config_file,
    )
