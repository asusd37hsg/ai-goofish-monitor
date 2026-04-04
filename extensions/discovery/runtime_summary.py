"""Discovery job runtime summary helpers."""
from __future__ import annotations

from typing import Any


RUNTIME_SUMMARY_COUNTER_KEYS = (
    "startup_guard_block_count",
    "startup_risk_block_count",
    "startup_login_redirect_count",
    "search_page_success_count",
    "search_page_empty_count",
    "search_items_seen",
    "search_risk_block_count",
    "search_login_redirect_count",
    "search_invalid_payload_count",
    "pagination_stop_count",
    "seller_items_seen",
    "stage1_reject_count",
    "seller_stage1_reject_count",
    "detail_fetch_attempt_count",
    "seller_detail_fetch_attempt_count",
    "detail_fetch_success_count",
    "seller_detail_fetch_success_count",
    "detail_fetch_fail_count",
    "seller_detail_fetch_fail_count",
    "ai_reject_count",
    "ai_request_fail_count",
    "ai_empty_response_count",
    "ai_json_parse_fail_count",
    "ai_schema_invalid_count",
    "ai_retry_success_count",
    "ai_repair_success_count",
    "ai_skipped_item_count",
    "seller_ai_reject_count",
    "seller_ai_request_fail_count",
    "seller_ai_json_parse_fail_count",
    "seller_ai_schema_invalid_count",
    "seller_ai_repair_success_count",
    "seller_ai_skipped_item_count",
    "score_reject_count",
    "seller_score_reject_count",
    "accepted_count",
    "seller_accepted_count",
)

RUNTIME_SUMMARY_REJECT_GROUPS = (
    "startup",
    "search",
    "pagination",
    "stage1",
    "seller_stage1",
    "detail_fetch",
    "seller_detail_fetch",
    "ai",
    "seller_ai",
    "ai_runtime",
    "seller_ai_runtime",
    "score",
    "seller_score",
)


def _coerce_counter(value: Any) -> int:
    try:
        return max(0, int(value or 0))
    except (TypeError, ValueError):
        return 0



def new_runtime_summary() -> dict[str, Any]:
    summary = {key: 0 for key in RUNTIME_SUMMARY_COUNTER_KEYS}
    summary["reject_reasons"] = {group: {} for group in RUNTIME_SUMMARY_REJECT_GROUPS}
    return summary



def normalize_runtime_summary(summary: dict[str, Any] | None) -> dict[str, Any]:
    normalized = dict(summary or {})
    for key in RUNTIME_SUMMARY_COUNTER_KEYS:
        normalized[key] = _coerce_counter(normalized.get(key, 0))

    reject_reasons = normalized.get("reject_reasons")
    if not isinstance(reject_reasons, dict):
        reject_reasons = {}
    normalized_reasons: dict[str, dict[str, int]] = dict(reject_reasons)
    for group in RUNTIME_SUMMARY_REJECT_GROUPS:
        group_counts = reject_reasons.get(group, {})
        normalized_reasons[group] = {
            str(reason): _coerce_counter(count)
            for reason, count in group_counts.items()
        } if isinstance(group_counts, dict) else {}
    normalized["reject_reasons"] = normalized_reasons
    return normalized



def increment_runtime_counter(summary: dict[str, Any], key: str, amount: int = 1) -> None:
    summary[key] = _coerce_counter(summary.get(key, 0)) + max(0, int(amount))



def record_reject_reason(summary: dict[str, Any], group: str, reason: str | None, amount: int = 1) -> None:
    normalized = normalize_runtime_summary(summary)
    summary["reject_reasons"] = normalized["reject_reasons"]
    group_counts = summary["reject_reasons"].setdefault(group, {})
    key = str(reason or "unspecified")
    group_counts[key] = _coerce_counter(group_counts.get(key, 0)) + max(0, int(amount))



def merge_runtime_summary(summary: dict[str, Any], delta: dict[str, Any] | None) -> dict[str, Any]:
    normalized_summary = normalize_runtime_summary(summary)
    normalized_delta = normalize_runtime_summary(delta)
    for key in RUNTIME_SUMMARY_COUNTER_KEYS:
        normalized_summary[key] = _coerce_counter(normalized_summary.get(key, 0)) + _coerce_counter(normalized_delta.get(key, 0))
    for group in RUNTIME_SUMMARY_REJECT_GROUPS:
        target_group = normalized_summary["reject_reasons"].setdefault(group, {})
        for reason, count in normalized_delta["reject_reasons"].get(group, {}).items():
            target_group[reason] = _coerce_counter(target_group.get(reason, 0)) + _coerce_counter(count)
    summary.clear()
    summary.update(normalized_summary)
    return summary
