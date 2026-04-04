"""Rule-based stage-1 discovery classifier."""
from __future__ import annotations

from dataclasses import dataclass

from extensions.discovery.config import DiscoveryConfig
from extensions.discovery.models import DiscoveryBlacklistKeyword, DiscoveryBlacklistSearchBehavior
from extensions.discovery.types import (
    DiscoveryBlacklistMatch,
    DiscoverySearchItem,
    DiscoveryStage1Decision,
    DiscoveryStage1Result,
)

POSITIVE_TERMS = (
    '软件', '源码', '脚本', '工具', '模板', '资料', '教程', '课程', '题库', '文档', '素材', '数据包', '图纸', '插件', '部署'
)
NEGATIVE_TERMS = (
    '上门', '代做', '陪练', '服务', '安装服务', '线下', '自提', '实体', '实物', '硬件', '播放器', '一机一码', '激活码', '账号出租'
)
HARD_REJECT_TERMS = ('上门', '线下', '实体', '实物', '一机一码', '激活码', '账号出租', '代做', '陪练')
AI_FALLBACK_TERMS = ('资源', '合集', '教程', '资料包', '软件包')


@dataclass(frozen=True)
class DiscoveryStage1Context:
    config: DiscoveryConfig
    blacklist_keywords: list[DiscoveryBlacklistKeyword]


class DiscoveryStage1Classifier:
    def evaluate(self, item: DiscoverySearchItem, context: DiscoveryStage1Context) -> DiscoveryStage1Result:
        haystack = ' '.join(
            part for part in [item.title, item.price_text or '', item.seller_nickname or ''] if part
        ).lower()
        blacklist_matches: list[DiscoveryBlacklistMatch] = []

        if item.price is not None and item.price <= context.config.thresholds.min_price:
            return DiscoveryStage1Result(
                decision=DiscoveryStage1Decision.REJECT,
                reject_reason=f'price <= {context.config.thresholds.min_price}',
            )

        for keyword in context.blacklist_keywords:
            normalized = (keyword.normalized_keyword or keyword.keyword).lower()
            if normalized and normalized in haystack:
                match = DiscoveryBlacklistMatch.from_keyword(keyword, matched_text=normalized)
                blacklist_matches.append(match)
                if keyword.search_behavior == DiscoveryBlacklistSearchBehavior.EXCLUDE:
                    return DiscoveryStage1Result(
                        decision=DiscoveryStage1Decision.REJECT,
                        reject_reason=f'blacklist exclude: {keyword.keyword}',
                        blacklist_matches=blacklist_matches,
                    )

        matched_positive_terms = [term for term in POSITIVE_TERMS if term in haystack]
        matched_negative_terms = [term for term in NEGATIVE_TERMS if term in haystack]

        if any(term in haystack for term in HARD_REJECT_TERMS):
            return DiscoveryStage1Result(
                decision=DiscoveryStage1Decision.REJECT,
                reject_reason='hard reject keyword hit',
                matched_positive_terms=matched_positive_terms,
                matched_negative_terms=matched_negative_terms,
                blacklist_matches=blacklist_matches,
            )

        if any(term in haystack for term in AI_FALLBACK_TERMS):
            return DiscoveryStage1Result(
                decision=DiscoveryStage1Decision.NEED_AI_FALLBACK,
                matched_positive_terms=matched_positive_terms,
                matched_negative_terms=matched_negative_terms,
                blacklist_matches=blacklist_matches,
            )

        if matched_positive_terms and not matched_negative_terms:
            return DiscoveryStage1Result(
                decision=DiscoveryStage1Decision.NEED_DETAIL,
                matched_positive_terms=matched_positive_terms,
                matched_negative_terms=matched_negative_terms,
                blacklist_matches=blacklist_matches,
            )

        return DiscoveryStage1Result(
            decision=DiscoveryStage1Decision.NEED_DETAIL,
            matched_positive_terms=matched_positive_terms,
            matched_negative_terms=matched_negative_terms,
            blacklist_matches=blacklist_matches,
        )
