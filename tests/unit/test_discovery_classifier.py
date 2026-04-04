from extensions.discovery.classifier import DiscoveryStage1Classifier, DiscoveryStage1Context
from extensions.discovery.config import DiscoveryConfig
from extensions.discovery.models import DiscoveryBlacklistKeyword
from extensions.discovery.types import DiscoverySearchItem, DiscoveryStage1Decision


def _context(*keywords: str) -> DiscoveryStage1Context:
    return DiscoveryStage1Context(
        config=DiscoveryConfig(),
        blacklist_keywords=[
            DiscoveryBlacklistKeyword(keyword=keyword, group_name="人工黑名单")
            for keyword in keywords
        ],
    )


def test_stage1_rejects_blacklist_hit():
    result = DiscoveryStage1Classifier().evaluate(
        DiscoverySearchItem(source_keyword="软件", page_index=1, title="永久激活码工具", price=9.9),
        _context("激活码"),
    )
    assert result.decision == DiscoveryStage1Decision.REJECT
    assert result.reject_reason == "blacklist: 激活码"
    assert [match.keyword for match in result.blacklist_matches] == ["激活码"]


def test_stage1_rejects_low_price_immediately():
    result = DiscoveryStage1Classifier().evaluate(
        DiscoverySearchItem(source_keyword="软件", page_index=1, title="外贸搜邮箱软件工具", price=2.0),
        _context(),
    )
    assert result.decision == DiscoveryStage1Decision.REJECT
    assert result.reject_reason == "price <= 2.0"


def test_stage1_allows_negated_blacklist_match_not_shown_as_match():
    result = DiscoveryStage1Classifier().evaluate(
        DiscoverySearchItem(source_keyword="软件", page_index=1, title="不是激活码，只是使用说明", price=9.9),
        _context("激活码"),
    )
    assert result.decision == DiscoveryStage1Decision.NEED_DETAIL
    assert result.blacklist_matches == []


def test_stage1_allows_negated_blacklist_match_with_space():
    result = DiscoveryStage1Classifier().evaluate(
        DiscoverySearchItem(source_keyword="软件", page_index=1, title="无需 激活码，直接交付", price=9.9),
        _context("激活码"),
    )
    assert result.decision == DiscoveryStage1Decision.NEED_DETAIL


def test_stage1_negation_prefix_handles_short_prefix():
    result = DiscoveryStage1Classifier().evaluate(
        DiscoverySearchItem(source_keyword="软件", page_index=1, title="非实体，网盘发货", price=9.9),
        _context("实体"),
    )
    assert result.decision == DiscoveryStage1Decision.NEED_DETAIL


def test_stage1_rejects_when_real_hit_exists_after_negated_hit():
    result = DiscoveryStage1Classifier().evaluate(
        DiscoverySearchItem(source_keyword="软件", page_index=1, title="不是激活码，但是送激活码", price=9.9),
        _context("激活码"),
    )
    assert result.decision == DiscoveryStage1Decision.REJECT
    assert result.reject_reason == "blacklist: 激活码"


def test_stage1_returns_need_detail_when_no_blacklist_hit():
    result = DiscoveryStage1Classifier().evaluate(
        DiscoverySearchItem(source_keyword="软件", page_index=1, title="外贸搜邮箱软件工具", price=19.9),
        _context("激活码"),
    )
    assert result.decision == DiscoveryStage1Decision.NEED_DETAIL
    assert result.reject_reason is None


def test_stage1_returns_first_effective_blacklist_match():
    result = DiscoveryStage1Classifier().evaluate(
        DiscoverySearchItem(source_keyword="软件", page_index=1, title="账号出租与激活码打包", price=19.9),
        _context("账号出租", "激活码"),
    )
    assert result.decision == DiscoveryStage1Decision.REJECT
    assert len(result.blacklist_matches) == 1
    assert result.blacklist_matches[0].keyword == "账号出租"
