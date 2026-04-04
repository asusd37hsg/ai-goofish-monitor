"""Discovery AI prompts."""
from __future__ import annotations

from extensions.discovery.types import DiscoveryItemDetail, DiscoverySearchItem, DiscoveryStage1Result


def build_discovery_ai_prompt(
    *,
    search_item: DiscoverySearchItem,
    item_detail: DiscoveryItemDetail,
    stage1_result: DiscoveryStage1Result,
) -> str:
    return f"""
你是 Discovery 候选商品评估器。请只输出 JSON，不要输出 Markdown，不要解释，不要输出代码块。

任务：判断一个闲鱼商品是否属于适合批量监控、可重复交付的需求型虚拟商品，并输出严格的离散等级与证据。

必须输出字段：
- virtual_level: "clear" | "probable" | "no"
- copyable_level: "full" | "partial" | "no"
- evidence: object，必须包含：
  - virtual: string
  - copyable: string
- summary: string
- hard_filter_reason: string|null

禁止输出：
- 任何分数
- score_breakdown
- 总分建议
- 额外字段
- Markdown 标记

搜索页信息：
- keyword: {search_item.source_keyword}
- title: {search_item.title}
- price: {search_item.price}
- wants_count: {search_item.wants_count}

详情页信息：
- description: {item_detail.description}
- seller_id: {item_detail.seller_id}
- seller_nickname: {item_detail.seller_nickname}
- view_count: {item_detail.view_count}
- seller_feedback_count: {item_detail.seller_feedback_count}

Stage1 初筛：
- decision: {stage1_result.decision}
- positive_terms: {stage1_result.matched_positive_terms}
- negative_terms: {stage1_result.matched_negative_terms}
- blacklist_matches: {[match.model_dump(mode='json') for match in stage1_result.blacklist_matches]}

判定标准：
1. virtual_level：
   - clear：明确是虚拟商品，如软件、源码、脚本、资料包、模板、素材、数据包等。
   - probable：大概率是虚拟商品，但证据不够充分。
   - no：无法确认是虚拟商品，或更像实物、服务、线下交付。
2. copyable_level：
   - full：可重复售卖，低边际成本，同一份内容可反复交付。
   - partial：主体可复用，但仍需要少量人工处理或个性化整理。
   - no：不可复制、一次性交付、强依赖人工、账号绑定或一机一码。

强约束：
1. evidence.virtual、evidence.copyable 必须分别给出一句简洁中文证据，不能留空，不能只重复 summary。
2. 如果明显是纯服务、一次性账号、实物/线下交付、激活码/一机一码，请给出 hard_filter_reason。
3. 若无法明确判断，按更保守方向输出：virtual_level 取 probable 或 no；copyable_level 取 partial 或 no。
4. summary 用一句简洁中文总结整体判断。
5. 只能输出一个合法 JSON 对象。
""".strip()
