"""Discovery scoring logic."""
from __future__ import annotations

from extensions.discovery.config import DiscoveryConfig
from extensions.discovery.types import (
    DiscoveryAIResult,
    DiscoveryCopyableLevel,
    DiscoveryItemDetail,
    DiscoveryScoreResult,
    DiscoverySearchItem,
    DiscoveryStage1Result,
    DiscoveryVirtualLevel,
)


def _percent_to_weighted_score(percent: float, weight: float) -> float:
    if weight <= 0:
        return 0.0
    return round(float(weight) * float(percent) / 100.0, 2)


def _match_band_score(value: float | int | None, bands) -> float:
    if value is None:
        return 0.0
    numeric = float(value)
    for band in bands:
        lower_ok = band.min is None or numeric >= float(band.min)
        upper_ok = band.max is None or numeric <= float(band.max)
        if lower_ok and upper_ok:
            return float(band.score)
    return 0.0


def _resolve_level_score(level: str | None, mapping) -> float:
    if not level:
        return 0.0
    if not hasattr(mapping, level):
        return 0.0
    return float(getattr(mapping, level))


def _cap_score(value: float, max_score: float) -> float:
    return min(float(value), float(max_score))


def _base_reason_payload(
    *,
    stage1_result: DiscoveryStage1Result,
    ai_result: DiscoveryAIResult | None = None,
) -> dict[str, dict]:
    payload: dict[str, dict] = {
        'stage1': stage1_result.model_dump(mode='json'),
    }
    if ai_result is not None:
        payload['ai'] = ai_result.model_dump(mode='json')
    return payload


def _reject_result(
    *,
    stage1_result: DiscoveryStage1Result,
    ai_result: DiscoveryAIResult | None,
    rejected_reason: str,
    summary: str,
    price_pass: bool,
) -> DiscoveryScoreResult:
    return DiscoveryScoreResult(
        accepted=False,
        rejected_reason=rejected_reason,
        price_pass=price_pass,
        score_total=0,
        summary=summary,
        hard_filter_reason=rejected_reason,
        reason_payload=_base_reason_payload(stage1_result=stage1_result, ai_result=ai_result),
    )


class DiscoveryScorer:
    def score(
        self,
        *,
        search_item: DiscoverySearchItem,
        item_detail: DiscoveryItemDetail,
        stage1_result: DiscoveryStage1Result,
        ai_result: DiscoveryAIResult,
        config: DiscoveryConfig,
    ) -> DiscoveryScoreResult:
        if stage1_result.decision == "reject":
            return _reject_result(
                stage1_result=stage1_result,
                ai_result=None,
                rejected_reason=str(stage1_result.reject_reason),
                summary=str(stage1_result.reject_reason),
                price_pass=False,
            )

        if ai_result.hard_filter_reason:
            return _reject_result(
                stage1_result=stage1_result,
                ai_result=ai_result,
                rejected_reason=ai_result.hard_filter_reason,
                summary=ai_result.summary,
                price_pass=(search_item.price or 0) > config.thresholds.min_price,
            )

        if str(ai_result.virtual_level) == DiscoveryVirtualLevel.NO.value:
            return _reject_result(
                stage1_result=stage1_result,
                ai_result=ai_result,
                rejected_reason='non-virtual item',
                summary=ai_result.summary,
                price_pass=(search_item.price or 0) > config.thresholds.min_price,
            )

        if str(ai_result.copyable_level) == DiscoveryCopyableLevel.NO.value:
            return _reject_result(
                stage1_result=stage1_result,
                ai_result=ai_result,
                rejected_reason='non-copyable item',
                summary=ai_result.summary,
                price_pass=(search_item.price or 0) > config.thresholds.min_price,
            )

        wants_count = item_detail.wants_count
        view_count = item_detail.view_count
        feedback_count = item_detail.seller_feedback_count
        price_value = search_item.price

        if price_value is None or price_value <= config.thresholds.min_price:
            return _reject_result(
                stage1_result=stage1_result,
                ai_result=ai_result,
                rejected_reason=f'price <= {config.thresholds.min_price}',
                summary=ai_result.summary,
                price_pass=False,
            )

        if wants_count is None:
            return _reject_result(
                stage1_result=stage1_result,
                ai_result=ai_result,
                rejected_reason='missing wants',
                summary=ai_result.summary,
                price_pass=True,
            )
        if wants_count < config.thresholds.min_wants:
            return _reject_result(
                stage1_result=stage1_result,
                ai_result=ai_result,
                rejected_reason=f'wants < {config.thresholds.min_wants}',
                summary=ai_result.summary,
                price_pass=True,
            )

        if view_count is None:
            return _reject_result(
                stage1_result=stage1_result,
                ai_result=ai_result,
                rejected_reason='missing views',
                summary=ai_result.summary,
                price_pass=True,
            )
        if view_count < config.thresholds.min_views:
            return _reject_result(
                stage1_result=stage1_result,
                ai_result=ai_result,
                rejected_reason=f'views < {config.thresholds.min_views}',
                summary=ai_result.summary,
                price_pass=True,
            )

        if feedback_count is not None and feedback_count < config.thresholds.min_seller_feedback_count:
            return _reject_result(
                stage1_result=stage1_result,
                ai_result=ai_result,
                rejected_reason=f'feedback < {config.thresholds.min_seller_feedback_count}',
                summary=ai_result.summary,
                price_pass=True,
            )

        wants_score = _cap_score(
            _percent_to_weighted_score(_match_band_score(wants_count, config.bands.item.wants), config.weights.item.wants),
            config.weights.item.wants,
        )
        virtual_score = _cap_score(
            _percent_to_weighted_score(
                _resolve_level_score(str(ai_result.virtual_level), config.levels.item.virtual),
                config.weights.item.virtual,
            ),
            config.weights.item.virtual,
        )
        copyable_score = _cap_score(
            _percent_to_weighted_score(
                _resolve_level_score(str(ai_result.copyable_level), config.levels.item.copyable),
                config.weights.item.copyable,
            ),
            config.weights.item.copyable,
        )
        views_score = _cap_score(
            _percent_to_weighted_score(_match_band_score(view_count, config.bands.item.views), config.weights.item.demand),
            config.weights.item.demand,
        )
        price_score = _cap_score(
            _percent_to_weighted_score(_match_band_score(price_value, config.bands.item.price), config.weights.item.price),
            config.weights.item.price,
        )

        breakdown: dict[str, float] = {
            'wants': wants_score,
            'virtual': virtual_score,
            'copyable': copyable_score,
            'views': views_score,
            'price': price_score,
        }

        score_total = sum(breakdown.values())
        score_total = max(0.0, min(100.0, round(score_total, 2)))
        accepted = score_total >= config.thresholds.candidate_item_score_min
        rejected_reason = None if accepted else f'score below threshold: {score_total}'
        return DiscoveryScoreResult(
            accepted=accepted,
            rejected_reason=rejected_reason,
            price_pass=(search_item.price or 0) > config.thresholds.min_price,
            score_total=score_total,
            score_breakdown=breakdown,
            summary=ai_result.summary,
            hard_filter_reason=ai_result.hard_filter_reason,
            is_virtual=ai_result.is_virtual,
            is_copyable=ai_result.is_copyable,
            has_demand=True,
            reason_payload=_base_reason_payload(stage1_result=stage1_result, ai_result=ai_result),
        )
