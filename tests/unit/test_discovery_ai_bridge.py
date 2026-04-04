import pytest

from extensions.discovery.ai_bridge import DiscoveryAIBridge
from extensions.discovery.types import (
    DiscoveryCopyableLevel,
    DiscoveryItemDetail,
    DiscoverySearchItem,
    DiscoveryStage1Decision,
    DiscoveryStage1Result,
    DiscoveryVirtualLevel,
)


class _FakeBridge(DiscoveryAIBridge):
    async def _request_json(self, prompt: str) -> str:  # noqa: ARG002
        return (
            '{"virtual_level": "clear", "copyable_level": "full", '
            '"evidence": {"virtual": "标题明确写软件包", "copyable": "描述说明可重复交付"}, '
            '"summary": "明确虚拟且可复制", "hard_filter_reason": null}'
        )


class _BrokenBridgeMissingEvidence(DiscoveryAIBridge):
    async def _request_json(self, prompt: str) -> str:  # noqa: ARG002
        return (
            '{"virtual_level": "clear", "copyable_level": "full", "summary": "ok", "hard_filter_reason": null}'
        )


class _BrokenBridgeMissingEvidenceField(DiscoveryAIBridge):
    async def _request_json(self, prompt: str) -> str:  # noqa: ARG002
        return (
            '{"virtual_level": "clear", "copyable_level": "full", '
            '"evidence": {"virtual": "标题明确写软件包"}, '
            '"summary": "ok", "hard_filter_reason": null}'
        )


class _BrokenBridgeMissingSummary(DiscoveryAIBridge):
    async def _request_json(self, prompt: str) -> str:  # noqa: ARG002
        return (
            '{"virtual_level": "clear", "copyable_level": "full", '
            '"evidence": {"virtual": "标题明确写软件包", "copyable": "描述说明可重复交付"}, '
            '"hard_filter_reason": null}'
        )


class _EdgeLevelBridge(DiscoveryAIBridge):
    async def _request_json(self, prompt: str) -> str:  # noqa: ARG002
        return (
            '{"virtual_level": "probable", "copyable_level": "partial", '
            '"evidence": {"virtual": "标题像软件资源", "copyable": "描述暗示需要少量人工处理"}, '
            '"summary": "边界情况", "hard_filter_reason": null, "score_breakdown": {"legacy": 99}, "score_total_suggestion": 100}'
        )


class _BrokenBridgeMissingHardFilterReason(DiscoveryAIBridge):
    async def _request_json(self, prompt: str) -> str:  # noqa: ARG002
        return (
            '{"virtual_level": "clear", "copyable_level": "full", '
            '"evidence": {"virtual": "标题明确写软件包", "copyable": "描述说明可重复交付"}, '
            '"summary": "ok"}'
        )


@pytest.mark.asyncio
async def test_ai_bridge_parses_required_json_fields_and_evidence():
    bridge = _FakeBridge(ai_client=object(), model_name='demo')
    result = await bridge.evaluate_item(
        search_item=DiscoverySearchItem(source_keyword='软件', page_index=1, title='测试软件'),
        item_detail=DiscoveryItemDetail(title='测试软件'),
        stage1_result=DiscoveryStage1Result(decision=DiscoveryStage1Decision.NEED_DETAIL),
    )
    assert result.virtual_level == DiscoveryVirtualLevel.CLEAR
    assert result.copyable_level == DiscoveryCopyableLevel.FULL
    assert result.evidence.virtual == '标题明确写软件包'
    assert result.evidence.copyable == '描述说明可重复交付'


@pytest.mark.asyncio
async def test_ai_bridge_rejects_missing_evidence_object():
    bridge = _BrokenBridgeMissingEvidence(ai_client=object(), model_name='demo')
    with pytest.raises(ValueError, match='missing evidence object'):
        await bridge.evaluate_item(
            search_item=DiscoverySearchItem(source_keyword='软件', page_index=1, title='测试软件'),
            item_detail=DiscoveryItemDetail(title='测试软件'),
            stage1_result=DiscoveryStage1Result(decision=DiscoveryStage1Decision.NEED_DETAIL),
        )


@pytest.mark.asyncio
async def test_ai_bridge_rejects_missing_nested_evidence_fields():
    bridge = _BrokenBridgeMissingEvidenceField(ai_client=object(), model_name='demo')
    with pytest.raises(Exception):
        await bridge.evaluate_item(
            search_item=DiscoverySearchItem(source_keyword='软件', page_index=1, title='测试软件'),
            item_detail=DiscoveryItemDetail(title='测试软件'),
            stage1_result=DiscoveryStage1Result(decision=DiscoveryStage1Decision.NEED_DETAIL),
        )


@pytest.mark.asyncio
async def test_ai_bridge_rejects_missing_summary():
    bridge = _BrokenBridgeMissingSummary(ai_client=object(), model_name='demo')
    with pytest.raises(Exception):
        await bridge.evaluate_item(
            search_item=DiscoverySearchItem(source_keyword='软件', page_index=1, title='测试软件'),
            item_detail=DiscoveryItemDetail(title='测试软件'),
            stage1_result=DiscoveryStage1Result(decision=DiscoveryStage1Decision.NEED_DETAIL),
        )


@pytest.mark.asyncio
async def test_ai_bridge_parses_edge_levels_and_ignores_legacy_free_score_fields():
    bridge = _EdgeLevelBridge(ai_client=object(), model_name='demo')
    result = await bridge.evaluate_item(
        search_item=DiscoverySearchItem(source_keyword='软件', page_index=1, title='测试软件'),
        item_detail=DiscoveryItemDetail(title='测试软件'),
        stage1_result=DiscoveryStage1Result(decision=DiscoveryStage1Decision.NEED_AI_FALLBACK),
    )
    assert result.virtual_level == DiscoveryVirtualLevel.PROBABLE
    assert result.copyable_level == DiscoveryCopyableLevel.PARTIAL
    assert not hasattr(result, 'score_breakdown')
    assert not hasattr(result, 'score_total_suggestion')


@pytest.mark.asyncio
async def test_ai_bridge_defaults_missing_hard_filter_reason_to_none():
    bridge = _BrokenBridgeMissingHardFilterReason(ai_client=object(), model_name='demo')
    result = await bridge.evaluate_item(
        search_item=DiscoverySearchItem(source_keyword='软件', page_index=1, title='测试软件'),
        item_detail=DiscoveryItemDetail(title='测试软件'),
        stage1_result=DiscoveryStage1Result(decision=DiscoveryStage1Decision.NEED_DETAIL),
    )
    assert result.hard_filter_reason is None
