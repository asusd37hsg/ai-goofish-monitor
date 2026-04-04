import pytest

from extensions.discovery.classifier import DiscoveryStage1Result
from extensions.discovery.config import DiscoveryConfig
from extensions.discovery.scorer import DiscoveryScorer
from extensions.discovery.types import (
    DiscoveryAIResult,
    DiscoveryCopyableLevel,
    DiscoveryItemDetail,
    DiscoverySearchItem,
    DiscoveryStage1Decision,
    DiscoveryVirtualLevel,
)


def _build_ai_result(**overrides):
    payload = {
        'virtual_level': 'clear',
        'copyable_level': 'full',
        'evidence': {
            'virtual': '标题与描述明确为软件包',
            'copyable': '商品说明支持重复交付',
        },
        'summary': '高需求可复制虚拟商品',
        'hard_filter_reason': None,
    }
    payload.update(overrides)
    return DiscoveryAIResult(**payload)


def _score_item(
    *,
    price=9.9,
    search_wants=60,
    detail_wants=60,
    views=6000,
    feedback=10,
    stage1_decision=DiscoveryStage1Decision.NEED_DETAIL,
    ai_result=None,
    config=None,
):
    scorer = DiscoveryScorer()
    return scorer.score(
        search_item=DiscoverySearchItem(
            source_keyword='软件',
            page_index=1,
            title='Hashcat GUI 软件',
            price=price,
            wants_count=search_wants,
        ),
        item_detail=DiscoveryItemDetail(
            title='Hashcat GUI 软件',
            wants_count=detail_wants,
            view_count=views,
            seller_feedback_count=feedback,
        ),
        stage1_result=DiscoveryStage1Result(
            decision=stage1_decision,
            reject_reason='stage1 rejected' if stage1_decision == DiscoveryStage1Decision.REJECT else None,
        ),
        ai_result=ai_result or _build_ai_result(),
        config=config or DiscoveryConfig(),
    )


def test_scorer_accepts_threshold_boundary():
    result = _score_item(config=DiscoveryConfig(thresholds={'candidate_item_score_min': 75}))
    assert result.accepted is True
    assert result.score_total == 84.4
    assert result.score_breakdown == {
        'wants': 20.4,
        'virtual': 23.0,
        'copyable': 20.0,
        'views': 16.0,
        'price': 5.0,
    }


def test_scorer_rejects_hard_filter_from_ai():
    result = _score_item(
        price=5.0,
        ai_result=_build_ai_result(hard_filter_reason='一机一码/激活码'),
        stage1_decision=DiscoveryStage1Decision.NEED_AI_FALLBACK,
    )
    assert result.accepted is False
    assert result.hard_filter_reason == '一机一码/激活码'


def test_scorer_rejects_non_virtual_item():
    result = _score_item(price=5.0, ai_result=_build_ai_result(virtual_level=DiscoveryVirtualLevel.NO))
    assert result.accepted is False
    assert result.hard_filter_reason == 'non-virtual item'


def test_scorer_rejects_non_copyable_item():
    result = _score_item(price=5.0, ai_result=_build_ai_result(copyable_level=DiscoveryCopyableLevel.NO))
    assert result.accepted is False
    assert result.hard_filter_reason == 'non-copyable item'


def test_scorer_rejects_low_views():
    result = _score_item(views=499)
    assert result.accepted is False
    assert result.hard_filter_reason == 'views < 500'


def test_scorer_rejects_low_feedback():
    result = _score_item(feedback=1)
    assert result.accepted is False
    assert result.hard_filter_reason == 'feedback < 2'


def test_scorer_rejects_low_price():
    result = _score_item(price=2.0)
    assert result.accepted is False
    assert result.hard_filter_reason == 'price <= 2.0'


def test_scorer_rejects_low_wants_from_detail():
    result = _score_item(detail_wants=29)
    assert result.accepted is False
    assert result.hard_filter_reason == 'wants < 30'


def test_scorer_uses_detail_wants_instead_of_search_summary():
    result = _score_item(search_wants=0, detail_wants=80)
    assert result.accepted is True
    assert result.score_breakdown['wants'] == 20.4


def test_scorer_rejects_when_detail_wants_missing_even_if_search_summary_high():
    result = _score_item(search_wants=999, detail_wants=None)
    assert result.accepted is False
    assert result.hard_filter_reason == 'missing wants'


def test_scorer_rejects_when_views_missing():
    result = _score_item(views=None)
    assert result.accepted is False
    assert result.hard_filter_reason == 'missing views'


def test_scorer_allows_missing_feedback_to_continue_scoring():
    result = _score_item(feedback=None)
    assert result.accepted is True
    assert 'feedback_count' not in result.score_breakdown
    assert result.hard_filter_reason is None
    assert result.score_total == 84.4


def test_scorer_rejects_when_stage1_already_rejected():
    result = _score_item(stage1_decision=DiscoveryStage1Decision.REJECT)
    assert result.accepted is False
    assert result.hard_filter_reason == 'stage1 rejected'
    assert result.reason_payload['stage1']['decision'] == DiscoveryStage1Decision.REJECT.value


def test_scorer_rejects_when_score_below_threshold():
    result = _score_item(
        price=3.0,
        detail_wants=30,
        views=1000,
        feedback=2,
        ai_result=_build_ai_result(
            virtual_level=DiscoveryVirtualLevel.PROBABLE,
            copyable_level=DiscoveryCopyableLevel.PARTIAL,
        ),
        config=DiscoveryConfig(thresholds={'candidate_item_score_min': 75}),
    )
    assert result.accepted is False
    assert result.score_total == 47.8


def test_scorer_reason_payload_preserves_ai_evidence_and_evidence_does_not_change_score():
    baseline = _score_item(config=DiscoveryConfig(thresholds={'candidate_item_score_min': 75}))
    changed = _score_item(
        ai_result=_build_ai_result(
            evidence={
                'virtual': '描述强调交付为源码压缩包',
                'copyable': '卖家说明同一份资源可以重复发货',
            }
        ),
        config=DiscoveryConfig(thresholds={'candidate_item_score_min': 75}),
    )
    assert baseline.score_total == changed.score_total
    assert changed.reason_payload['ai']['evidence']['virtual'] == '描述强调交付为源码压缩包'
    assert changed.reason_payload['ai']['evidence']['copyable'] == '卖家说明同一份资源可以重复发货'


@pytest.mark.parametrize(
    ('wants', 'accepted', 'expected_score'),
    [
        (29, False, None),
        (30, True, 11.33),
        (49, True, 11.33),
        (50, True, 20.4),
        (99, True, 20.4),
        (100, True, 27.2),
        (199, True, 27.2),
        (200, True, 34.0),
    ],
)
def test_scorer_wants_band_boundaries(wants, accepted, expected_score):
    result = _score_item(detail_wants=wants, config=DiscoveryConfig(thresholds={'candidate_item_score_min': 0}))
    assert result.accepted is accepted
    if accepted:
        assert result.score_breakdown['wants'] == expected_score
    else:
        assert result.hard_filter_reason == 'wants < 30'


@pytest.mark.parametrize(
    ('views', 'accepted', 'expected_score'),
    [
        (499, False, None),
        (500, True, 6.4),
        (999, True, 6.4),
        (1000, True, 10.67),
        (4999, True, 10.67),
        (5000, True, 16.0),
    ],
)
def test_scorer_views_band_boundaries(views, accepted, expected_score):
    result = _score_item(views=views, config=DiscoveryConfig(thresholds={'candidate_item_score_min': 0}))
    assert result.accepted is accepted
    if accepted:
        assert result.score_breakdown['views'] == expected_score
    else:
        assert result.hard_filter_reason == 'views < 500'


def test_scorer_missing_feedback_no_longer_produces_reason():
    result = _score_item(feedback=None, config=DiscoveryConfig(thresholds={'candidate_item_score_min': 0}))
    assert result.accepted is True
    assert result.rejected_reason is None
    assert result.hard_filter_reason is None


@pytest.mark.parametrize(
    ('price', 'accepted', 'expected_score'),
    [
        (2.0, False, None),
        (2.01, True, 2.0),
        (4.99, True, 2.0),
        (5.0, True, 5.0),
        (9.99, True, 5.0),
        (10.0, True, 7.0),
        (30.0, True, 7.0),
        (30.01, True, 5.0),
        (50.0, True, 5.0),
        (50.01, True, 3.0),
    ],
)
def test_scorer_price_band_boundaries(price, accepted, expected_score):
    result = _score_item(price=price, config=DiscoveryConfig(thresholds={'candidate_item_score_min': 0}))
    assert result.accepted is accepted
    if accepted:
        assert result.score_breakdown['price'] == expected_score
    else:
        assert result.hard_filter_reason == 'price <= 2.0'


def test_scorer_rejects_threshold_boundary_below_seventy_five():
    config = DiscoveryConfig(
        thresholds={'candidate_item_score_min': 75},
        weights={'item': {'wants': 100, 'virtual': 0, 'copyable': 0, 'demand': 0, 'price': 0}},
        levels={'item': {'virtual': {'clear': 0, 'probable': 0, 'no': 0}, 'copyable': {'full': 0, 'partial': 0, 'no': 0}}},
        bands={'item': {'wants': [{'min': 30, 'score': 74.99}], 'views': [{'min': 1000, 'score': 0}], 'price': [{'min': 2.01, 'score': 0}]}}
    )
    result = _score_item(config=config)
    assert result.score_total == 74.99
    assert result.accepted is False


def test_scorer_accepts_threshold_boundary_at_seventy_five():
    config = DiscoveryConfig(
        thresholds={'candidate_item_score_min': 75},
        weights={'item': {'wants': 100, 'virtual': 0, 'copyable': 0, 'demand': 0, 'price': 0}},
        levels={'item': {'virtual': {'clear': 0, 'probable': 0, 'no': 0}, 'copyable': {'full': 0, 'partial': 0, 'no': 0}}},
        bands={'item': {'wants': [{'min': 30, 'score': 75}], 'views': [{'min': 1000, 'score': 0}], 'price': [{'min': 2.01, 'score': 0}]}}
    )
    result = _score_item(config=config)
    assert result.score_total == 75.0
    assert result.accepted is True


def test_scorer_ignores_legacy_ai_free_score_fields():
    baseline = _score_item(config=DiscoveryConfig(thresholds={'candidate_item_score_min': 0}))
    legacy_ai_result = DiscoveryAIResult(
        virtual_level='clear',
        copyable_level='full',
        evidence={
            'virtual': '标题与描述明确为软件包',
            'copyable': '商品说明支持重复交付',
        },
        summary='高需求可复制虚拟商品',
        hard_filter_reason=None,
        score_breakdown={'legacy_bonus': 999},
        score_total_suggestion=100,
    )
    changed = _score_item(ai_result=legacy_ai_result, config=DiscoveryConfig(thresholds={'candidate_item_score_min': 0}))
    assert changed.score_total == baseline.score_total
    assert changed.score_breakdown == baseline.score_breakdown


def test_scorer_respects_custom_item_bands_and_weights_from_config():
    default_result = _score_item(config=DiscoveryConfig(thresholds={'candidate_item_score_min': 0}))
    custom_result = _score_item(
        config=DiscoveryConfig(
            thresholds={'candidate_item_score_min': 0},
            weights={'item': {'wants': 35, 'virtual': 20, 'copyable': 18, 'demand': 15, 'price': 7}},
            bands={'item': {'wants': [{'min': 30, 'max': 99, 'score': 35}], 'views': [{'min': 1000, 'score': 12}], 'price': [{'min': 2.01, 'score': 7}]}}
        )
    )
    assert custom_result.score_total != default_result.score_total
    assert custom_result.score_breakdown['wants'] == 35.0
    assert custom_result.score_breakdown['views'] == 12.0


def test_scorer_caps_total_score_at_one_hundred():
    result = _score_item(
        config=DiscoveryConfig(
            thresholds={'candidate_item_score_min': 0},
            weights={'item': {'wants': 100, 'virtual': 100, 'copyable': 100, 'demand': 100, 'price': 100}},
            levels={'item': {'virtual': {'clear': 100, 'probable': 100, 'no': 0}, 'copyable': {'full': 100, 'partial': 100, 'no': 0}}},
            bands={'item': {'wants': [{'min': 30, 'score': 100}], 'views': [{'min': 1000, 'score': 100}], 'price': [{'min': 2.01, 'score': 100}]}}
        )
    )
    assert result.score_total == 100.0
