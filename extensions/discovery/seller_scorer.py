"""Discovery seller scoring logic."""
from __future__ import annotations

from extensions.discovery.config import DiscoveryConfig, DiscoveryScoreBand
from extensions.discovery.models import DiscoveryCandidateItem
from extensions.discovery.types import DiscoverySellerProfile, DiscoverySellerScoreResult


def _round_score(value: float) -> float:
    return round(max(0.0, min(100.0, float(value))), 2)


def _percent_to_weighted_score(percent: float, weight: float) -> float:
    if weight <= 0:
        return 0.0
    return round(float(weight) * float(percent) / 100.0, 2)


def _match_band_score(value: float | int | None, bands: list[DiscoveryScoreBand]) -> float:
    if value is None:
        return 0.0
    numeric = float(value)
    for band in bands:
        lower_ok = band.min is None or numeric >= float(band.min)
        upper_ok = band.max is None or numeric <= float(band.max)
        if lower_ok and upper_ok:
            return float(band.score)
    return 0.0


def _cap_score(value: float, max_score: float) -> float:
    return min(float(value), float(max_score))


def _compute_average_score(candidate_items: list[DiscoveryCandidateItem]) -> float | None:
    if not candidate_items:
        return None
    total = sum(float(item.score_total or 0.0) for item in candidate_items)
    return _round_score(total / len(candidate_items))


def _compute_virtual_inventory_share(candidate_items: list[DiscoveryCandidateItem]) -> tuple[int, float]:
    candidate_count = len(candidate_items)
    if candidate_count <= 0:
        return 0, 0.0
    virtual_count = sum(1 for item in candidate_items if item.is_virtual)
    share = round((virtual_count / candidate_count) * 100.0, 2)
    return virtual_count, share


class DiscoverySellerScorer:
    def score(
        self,
        *,
        seller_profile: DiscoverySellerProfile,
        candidate_items: list[DiscoveryCandidateItem],
        config: DiscoveryConfig,
    ) -> DiscoverySellerScoreResult:
        candidate_count = len(candidate_items)
        average_score = _compute_average_score(candidate_items)
        virtual_count, virtual_share = _compute_virtual_inventory_share(candidate_items)
        feedback_count = int(seller_profile.feedback_count or 0)

        breakdown = {
            "candidate_count": _cap_score(
                _percent_to_weighted_score(
                    _match_band_score(candidate_count, config.bands.seller.candidate_count),
                    config.weights.seller.candidate_count,
                ),
                config.weights.seller.candidate_count,
            ),
            "average_score": _cap_score(
                _percent_to_weighted_score(
                    _match_band_score(average_score, config.bands.seller.average_score),
                    config.weights.seller.average_score,
                ),
                config.weights.seller.average_score,
            ),
            "virtual_inventory": _cap_score(
                _percent_to_weighted_score(
                    _match_band_score(virtual_share, config.bands.seller.virtual_inventory_share),
                    config.weights.seller.virtual_inventory,
                ),
                config.weights.seller.virtual_inventory,
            ),
            "feedback_count": _cap_score(
                _percent_to_weighted_score(
                    _match_band_score(feedback_count, config.bands.seller.feedback_count),
                    config.weights.seller.feedback_count,
                ),
                config.weights.seller.feedback_count,
            ),
        }
        score_total = _round_score(sum(breakdown.values()))
        accepted = candidate_count > 0 and score_total >= config.thresholds.candidate_seller_score_min

        title_samples = [item.title for item in seller_profile.items[:5] if item.title]
        theme_summary = "；".join(title_samples) if title_samples else None
        summary = (
            f"候选{candidate_count}个，候选均分{average_score if average_score is not None else '-'}，"
            f"虚拟占比{virtual_share:.2f}%，评价{feedback_count}条。"
        )

        return DiscoverySellerScoreResult(
            accepted=accepted,
            score_total=score_total,
            score_breakdown=breakdown,
            summary=summary,
            theme_summary=theme_summary,
            feedback_count=feedback_count,
            candidate_item_count=candidate_count,
            virtual_item_count=virtual_count,
            average_candidate_score=average_score,
            raw_payload={
                "title_samples": title_samples,
                "seller_item_count_scanned": len(seller_profile.items),
                "virtual_inventory_share": virtual_share,
            },
        )
