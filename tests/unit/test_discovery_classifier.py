from extensions.discovery.classifier import DiscoveryStage1Classifier, DiscoveryStage1Context
from extensions.discovery.config import DiscoveryConfig
from extensions.discovery.models import DiscoveryBlacklistKeyword, DiscoveryBlacklistSearchBehavior, DiscoveryBlacklistScoreBehavior
from extensions.discovery.types import DiscoveryStage1Decision, DiscoverySearchItem


def test_stage1_rejects_blacklist_exclude():
    classifier = DiscoveryStage1Classifier()
    context = DiscoveryStage1Context(
        config=DiscoveryConfig(),
        blacklist_keywords=[
            DiscoveryBlacklistKeyword(
                keyword="激活码",
                group_name="默认排除词",
                search_behavior=DiscoveryBlacklistSearchBehavior.EXCLUDE,
                score_behavior=DiscoveryBlacklistScoreBehavior.REJECT,
            )
        ],
    )
    result = classifier.evaluate(
        DiscoverySearchItem(source_keyword="软件", page_index=1, title="永久激活码工具", price=9.9),
        context,
    )
    assert result.decision == DiscoveryStage1Decision.REJECT
    assert 'blacklist exclude' in str(result.reject_reason)


def test_stage1_does_not_reject_low_search_wants_before_detail():
    classifier = DiscoveryStage1Classifier()
    context = DiscoveryStage1Context(config=DiscoveryConfig(), blacklist_keywords=[])
    result = classifier.evaluate(
        DiscoverySearchItem(source_keyword="软件", page_index=1, title="外贸搜邮箱软件工具", price=19.9, wants_count=20),
        context,
    )
    assert result.decision == DiscoveryStage1Decision.NEED_DETAIL
    assert result.reject_reason is None


def test_stage1_does_not_reject_missing_search_wants_before_detail():
    classifier = DiscoveryStage1Classifier()
    context = DiscoveryStage1Context(config=DiscoveryConfig(), blacklist_keywords=[])
    result = classifier.evaluate(
        DiscoverySearchItem(source_keyword="软件", page_index=1, title="外贸搜邮箱软件工具", price=19.9, wants_count=None),
        context,
    )
    assert result.decision == DiscoveryStage1Decision.NEED_DETAIL


def test_stage1_rejects_low_price_immediately():
    classifier = DiscoveryStage1Classifier()
    context = DiscoveryStage1Context(config=DiscoveryConfig(), blacklist_keywords=[])
    result = classifier.evaluate(
        DiscoverySearchItem(source_keyword="软件", page_index=1, title="外贸搜邮箱软件工具", price=2.0, wants_count=80),
        context,
    )
    assert result.decision == DiscoveryStage1Decision.REJECT
    assert result.reject_reason == "price <= 2.0"


def test_stage1_rejects_hard_reject_term():
    classifier = DiscoveryStage1Classifier()
    context = DiscoveryStage1Context(config=DiscoveryConfig(), blacklist_keywords=[])
    result = classifier.evaluate(
        DiscoverySearchItem(source_keyword="软件", page_index=1, title="上门安装软件服务", price=19.9, wants_count=80),
        context,
    )
    assert result.decision == DiscoveryStage1Decision.REJECT
    assert result.reject_reason == "hard reject keyword hit"
    assert "上门" in result.matched_negative_terms


def test_stage1_blacklist_deprioritize_does_not_reject_or_affect_decision():
    classifier = DiscoveryStage1Classifier()
    context = DiscoveryStage1Context(
        config=DiscoveryConfig(),
        blacklist_keywords=[
            DiscoveryBlacklistKeyword(
                keyword="软件",
                group_name="默认排除词",
                search_behavior=DiscoveryBlacklistSearchBehavior.DEPRIORITIZE,
                score_behavior=DiscoveryBlacklistScoreBehavior.PENALIZE,
            )
        ],
    )
    result = classifier.evaluate(
        DiscoverySearchItem(source_keyword="软件", page_index=1, title="外贸搜邮箱软件工具", price=19.9, wants_count=80),
        context,
    )
    assert result.decision == DiscoveryStage1Decision.NEED_DETAIL
    assert len(result.blacklist_matches) == 1
    assert result.blacklist_matches[0].search_behavior == DiscoveryBlacklistSearchBehavior.DEPRIORITIZE.value
    assert result.blacklist_matches[0].score_behavior == DiscoveryBlacklistScoreBehavior.PENALIZE.value


def test_stage1_routes_low_confidence_items_to_detail_instead_of_rejecting():
    classifier = DiscoveryStage1Classifier()
    context = DiscoveryStage1Context(config=DiscoveryConfig(), blacklist_keywords=[])
    result = classifier.evaluate(
        DiscoverySearchItem(source_keyword="其他", page_index=1, title="普通商品", price=19.9, wants_count=80),
        context,
    )
    assert result.decision == DiscoveryStage1Decision.NEED_DETAIL
    assert result.reject_reason is None


def test_stage1_marks_detail_for_positive_virtual_item():
    classifier = DiscoveryStage1Classifier()
    context = DiscoveryStage1Context(config=DiscoveryConfig(), blacklist_keywords=[])
    result = classifier.evaluate(
        DiscoverySearchItem(source_keyword="软件", page_index=1, title="外贸搜邮箱软件工具", price=19.9, wants_count=80),
        context,
    )
    assert result.decision == DiscoveryStage1Decision.NEED_DETAIL
    assert '软件' in result.matched_positive_terms


def test_stage1_marks_ai_fallback_for_ambiguous_resource_bundle():
    classifier = DiscoveryStage1Classifier()
    context = DiscoveryStage1Context(config=DiscoveryConfig(), blacklist_keywords=[])
    result = classifier.evaluate(
        DiscoverySearchItem(source_keyword="资料包", page_index=1, title="职教资料包合集", price=12.0, wants_count=40),
        context,
    )
    assert result.decision == DiscoveryStage1Decision.NEED_AI_FALLBACK
