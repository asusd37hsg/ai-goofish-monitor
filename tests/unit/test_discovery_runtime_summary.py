from extensions.discovery.runtime_summary import merge_runtime_summary, new_runtime_summary, normalize_runtime_summary


def test_runtime_summary_backfills_new_search_counters():
    summary = normalize_runtime_summary({'search_items_seen': 3})

    assert summary['search_items_seen'] == 3
    assert summary['startup_guard_block_count'] == 0
    assert summary['startup_risk_block_count'] == 0
    assert summary['startup_login_redirect_count'] == 0
    assert summary['search_page_success_count'] == 0
    assert summary['search_risk_block_count'] == 0
    assert summary['pagination_stop_count'] == 0
    assert summary['ai_request_fail_count'] == 0
    assert summary['ai_schema_invalid_count'] == 0
    assert summary['seller_ai_request_fail_count'] == 0
    assert summary['reject_reasons']['startup'] == {}
    assert summary['reject_reasons']['search'] == {}



def test_runtime_summary_merge_accumulates_search_failure_groups():
    target = new_runtime_summary()
    delta = {
        'search_page_success_count': 2,
        'search_invalid_payload_count': 1,
        'pagination_stop_count': 1,
        'reject_reasons': {
            'search': {'search_invalid_payload: missing resultList': 1},
            'pagination': {'search_invalid_payload': 1},
        },
    }

    merged = merge_runtime_summary(target, delta)

    assert merged['search_page_success_count'] == 2
    assert merged['search_invalid_payload_count'] == 1
    assert merged['pagination_stop_count'] == 1
    assert merged['reject_reasons']['search']['search_invalid_payload: missing resultList'] == 1
    assert merged['reject_reasons']['pagination']['search_invalid_payload'] == 1
