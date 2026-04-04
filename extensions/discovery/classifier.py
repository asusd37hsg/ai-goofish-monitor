"""Rule-based stage-1 discovery classifier."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Final

from extensions.discovery.config import DiscoveryConfig
from extensions.discovery.models import DiscoveryBlacklistKeyword
from extensions.discovery.types import (
    DiscoveryBlacklistMatch,
    DiscoverySearchItem,
    DiscoveryStage1Decision,
    DiscoveryStage1Result,
)

NEGATION_PREFIXES: Final[tuple[str, ...]] = (
    "不需要",
    "不支持",
    "不是",
    "不含",
    "不带",
    "无需",
    "无须",
    "没有",
    "不",
    "非",
    "无",
    "未",
    "免",
)


@dataclass(frozen=True)
class DiscoveryStage1Context:
    config: DiscoveryConfig
    blacklist_keywords: list[DiscoveryBlacklistKeyword]


def _build_haystack(item: DiscoverySearchItem) -> str:
    return " ".join(
        part.strip().lower()
        for part in [item.title, item.price_text or "", item.seller_nickname or ""]
        if str(part or "").strip()
    )


def _is_negated_match(haystack: str, *, match_start: int) -> bool:
    if match_start <= 0:
        return False
    prefix_end = match_start
    while prefix_end > 0 and haystack[prefix_end - 1].isspace():
        prefix_end -= 1
    for prefix in NEGATION_PREFIXES:
        prefix_start = prefix_end - len(prefix)
        if prefix_start < 0:
            continue
        if haystack[prefix_start:prefix_end] == prefix:
            return True
    return False


def _find_blacklist_match(haystack: str, keyword: DiscoveryBlacklistKeyword) -> DiscoveryBlacklistMatch | None:
    normalized = (keyword.normalized_keyword or keyword.keyword).strip().lower()
    if not normalized:
        return None

    start = 0
    while True:
        match_start = haystack.find(normalized, start)
        if match_start < 0:
            return None
        if not _is_negated_match(haystack, match_start=match_start):
            return DiscoveryBlacklistMatch.from_keyword(keyword, matched_text=normalized)
        start = match_start + len(normalized)


class DiscoveryStage1Classifier:
    def evaluate(self, item: DiscoverySearchItem, context: DiscoveryStage1Context) -> DiscoveryStage1Result:
        if item.price is not None and item.price <= context.config.thresholds.min_price:
            return DiscoveryStage1Result(
                decision=DiscoveryStage1Decision.REJECT,
                reject_reason=f"price <= {context.config.thresholds.min_price}",
            )

        haystack = _build_haystack(item)
        for keyword in context.blacklist_keywords:
            match = _find_blacklist_match(haystack, keyword)
            if match is None:
                continue
            return DiscoveryStage1Result(
                decision=DiscoveryStage1Decision.REJECT,
                reject_reason=f"blacklist: {keyword.keyword}",
                blacklist_matches=[match],
            )

        return DiscoveryStage1Result(decision=DiscoveryStage1Decision.NEED_DETAIL)
