import pytest

from extensions.discovery.config import DiscoveryConfig
from extensions.discovery.models import DiscoveryCandidateItem
from extensions.discovery.seller_scorer import DiscoverySellerScorer
from extensions.discovery.types import DiscoverySellerProfile


def _candidate(score: float, is_virtual: bool = True) -> DiscoveryCandidateItem:
    return DiscoveryCandidateItem(
        job_id="job-1",
        group_name="job-1",
        title=f"item-{score}",
        is_virtual=is_virtual,
        score_total=score,
    )


def test_seller_scorer_does_not_accept_single_high_value_source_seller():
    scorer = DiscoverySellerScorer()
    config = DiscoveryConfig()
    result = scorer.score(
        seller_profile=DiscoverySellerProfile(
            seller_id="seller-1",
            seller_nickname="alpha",
            feedback_count=5,
            items=[],
        ),
        candidate_items=[_candidate(95)],
        config=config,
    )

    assert result.accepted is False
    assert result.score_total < config.thresholds.candidate_seller_score_min
    assert result.candidate_item_count == 1
    assert result.virtual_item_count == 1
    assert result.feedback_count == 5
    assert result.average_candidate_score == 95.0
    assert result.score_breakdown == {
        "candidate_count": 10.0,
        "average_score": 30.0,
        "virtual_inventory": 20.0,
        "feedback_count": 4.0,
    }


def test_seller_scorer_rejects_when_score_below_threshold():
    scorer = DiscoverySellerScorer()
    config = DiscoveryConfig(
        thresholds={
            "candidate_seller_score_min": 80,
        }
    )
    result = scorer.score(
        seller_profile=DiscoverySellerProfile(
            seller_id="seller-2",
            feedback_count=0,
            items=[],
        ),
        candidate_items=[_candidate(50, is_virtual=False)],
        config=config,
    )

    assert result.accepted is False
    assert result.score_total < 80


def test_seller_scorer_uses_band_scores_for_candidates_average_virtual_and_feedback():
    scorer = DiscoverySellerScorer()
    config = DiscoveryConfig()
    result = scorer.score(
        seller_profile=DiscoverySellerProfile(
            seller_id="seller-3",
            feedback_count=50,
            items=[],
        ),
        candidate_items=[_candidate(80), _candidate(90), _candidate(95, is_virtual=False)],
        config=config,
    )

    assert result.candidate_item_count == 3
    assert result.virtual_item_count == 2
    assert result.average_candidate_score == 88.33
    assert result.accepted is False
    assert result.score_breakdown["candidate_count"] == 32.0
    assert result.score_breakdown["average_score"] == 18.0
    assert result.score_breakdown["virtual_inventory"] == 14.0
    assert result.score_breakdown["feedback_count"] == 10.0
    assert result.score_total == 74.0
    assert result.raw_payload["virtual_inventory_share"] == 66.67


def test_seller_scorer_accepted_boundary_at_eighty():
    scorer = DiscoverySellerScorer()
    config = DiscoveryConfig(
        bands={
            "seller": {
                "candidate_count": [{"min": 1, "max": 1, "score": 30}],
                "average_score": [{"min": 80, "score": 20}],
                "virtual_inventory_share": [{"min": 70, "score": 20}],
                "feedback_count": [{"min": 2, "score": 10}],
            }
        }
    )
    result = scorer.score(
        seller_profile=DiscoverySellerProfile(
            seller_id="seller-4",
            feedback_count=2,
            items=[],
        ),
        candidate_items=[_candidate(80)],
        config=config,
    )

    assert result.score_total == 80.0
    assert result.accepted is True


def test_seller_scorer_rejects_boundary_below_eighty():
    scorer = DiscoverySellerScorer()
    config = DiscoveryConfig(
        thresholds={"candidate_seller_score_min": 80},
        bands={
            "seller": {
                "candidate_count": [{"min": 1, "max": 1, "score": 30}],
                "average_score": [{"min": 80, "score": 20}],
                "virtual_inventory_share": [{"min": 70, "score": 20}],
                "feedback_count": [{"min": 2, "score": 9.99}],
            }
        },
    )
    result = scorer.score(
        seller_profile=DiscoverySellerProfile(seller_id="seller-4b", feedback_count=2, items=[]),
        candidate_items=[_candidate(80)],
        config=config,
    )
    assert result.score_total == 79.99
    assert result.accepted is False


@pytest.mark.parametrize(
    ("scores", "expected"),
    [
        ([95], 10.0),
        ([95, 95], 22.0),
        ([95, 95, 95], 32.0),
        ([95, 95, 95, 95], 40.0),
    ],
)
def test_seller_scorer_candidate_count_band_boundaries(scores, expected):
    scorer = DiscoverySellerScorer()
    result = scorer.score(
        seller_profile=DiscoverySellerProfile(seller_id="seller-count", feedback_count=5, items=[]),
        candidate_items=[_candidate(score) for score in scores],
        config=DiscoveryConfig(),
    )
    assert result.score_breakdown["candidate_count"] == expected


@pytest.mark.parametrize(
    ("scores", "expected"),
    [
        ([79.99], 0.0),
        ([80], 10.0),
        ([84.99], 10.0),
        ([85], 18.0),
        ([89.99], 18.0),
        ([90], 25.0),
        ([94.99], 25.0),
        ([95], 30.0),
    ],
)
def test_seller_scorer_average_score_band_boundaries(scores, expected):
    scorer = DiscoverySellerScorer()
    result = scorer.score(
        seller_profile=DiscoverySellerProfile(seller_id="seller-avg", feedback_count=5, items=[]),
        candidate_items=[_candidate(score) for score in scores],
        config=DiscoveryConfig(),
    )
    assert result.score_breakdown["average_score"] == expected


@pytest.mark.parametrize(
    ("virtual_flags", "expected"),
    [
        ([False, False, False], 0.0),
        ([True, False, False, False, False, False, False, False, False, False], 0.0),
        ([True, True, True], 20.0),
        ([True, True, True, False], 20.0),
        ([True, True, False, False], 14.0),
        ([True, False, False], 8.0),
        ([True, True, False], 14.0),
        ([True, True, True, True, True, True, True, False, False, False], 20.0),
    ],
)
def test_seller_scorer_virtual_inventory_share_boundaries(virtual_flags, expected):
    scorer = DiscoverySellerScorer()
    items = [_candidate(90, is_virtual=flag) for flag in virtual_flags]
    result = scorer.score(
        seller_profile=DiscoverySellerProfile(seller_id="seller-virtual", feedback_count=5, items=[]),
        candidate_items=items,
        config=DiscoveryConfig(),
    )
    assert result.score_breakdown["virtual_inventory"] == expected


@pytest.mark.parametrize(
    ("feedback_count", "expected"),
    [
        (1, 0.0),
        (2, 4.0),
        (9, 4.0),
        (10, 7.0),
        (49, 7.0),
        (50, 10.0),
    ],
)
def test_seller_scorer_feedback_band_boundaries(feedback_count, expected):
    scorer = DiscoverySellerScorer()
    result = scorer.score(
        seller_profile=DiscoverySellerProfile(seller_id="seller-feedback", feedback_count=feedback_count, items=[]),
        candidate_items=[_candidate(90), _candidate(90)],
        config=DiscoveryConfig(),
    )
    assert result.score_breakdown["feedback_count"] == expected


def test_seller_scorer_rejects_when_candidate_items_empty():
    scorer = DiscoverySellerScorer()
    result = scorer.score(
        seller_profile=DiscoverySellerProfile(seller_id="seller-empty", feedback_count=50, items=[]),
        candidate_items=[],
        config=DiscoveryConfig(),
    )
    assert result.accepted is False
    assert result.candidate_item_count == 0
    assert result.score_breakdown == {
        "candidate_count": 0.0,
        "average_score": 0.0,
        "virtual_inventory": 0.0,
        "feedback_count": 10.0,
    }


def test_seller_scorer_respects_custom_seller_bands_and_weights_from_config():
    scorer = DiscoverySellerScorer()
    default_result = scorer.score(
        seller_profile=DiscoverySellerProfile(seller_id="seller-custom-default", feedback_count=10, items=[]),
        candidate_items=[_candidate(90), _candidate(90)],
        config=DiscoveryConfig(),
    )
    custom_result = scorer.score(
        seller_profile=DiscoverySellerProfile(seller_id="seller-custom", feedback_count=10, items=[]),
        candidate_items=[_candidate(90), _candidate(90)],
        config=DiscoveryConfig(
            thresholds={"candidate_seller_score_min": 0},
            weights={"seller": {"candidate_count": 50, "average_score": 20, "virtual_inventory": 20, "feedback_count": 10}},
            bands={
                "seller": {
                    "candidate_count": [{"min": 2, "score": 50}],
                    "average_score": [{"min": 90, "score": 20}],
                    "virtual_inventory_share": [{"min": 100, "score": 20}],
                    "feedback_count": [{"min": 10, "score": 10}],
                }
            },
        ),
    )
    assert custom_result.score_total != default_result.score_total
    assert custom_result.score_breakdown == {
        "candidate_count": 50.0,
        "average_score": 20.0,
        "virtual_inventory": 20.0,
        "feedback_count": 10.0,
    }


def test_seller_scorer_caps_total_score_at_one_hundred():
    scorer = DiscoverySellerScorer()
    result = scorer.score(
        seller_profile=DiscoverySellerProfile(seller_id="seller-cap", feedback_count=999, items=[]),
        candidate_items=[_candidate(99), _candidate(99), _candidate(99), _candidate(99)],
        config=DiscoveryConfig(
            thresholds={"candidate_seller_score_min": 0},
            weights={"seller": {"candidate_count": 100, "average_score": 100, "virtual_inventory": 100, "feedback_count": 100}},
            bands={
                "seller": {
                    "candidate_count": [{"min": 1, "score": 100}],
                    "average_score": [{"min": 1, "score": 100}],
                    "virtual_inventory_share": [{"min": 1, "score": 100}],
                    "feedback_count": [{"min": 1, "score": 100}],
                }
            },
        ),
    )
    assert result.score_total == 100.0
