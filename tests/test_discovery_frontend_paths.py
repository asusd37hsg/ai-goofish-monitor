from __future__ import annotations

from pathlib import Path


REPO_ROOT = Path(__file__).resolve().parents[1]


def read_repo_file(relative_path: str) -> str:
    return (REPO_ROOT / relative_path).read_text(encoding="utf-8")


def test_discovery_frontend_route_sidebar_and_api_files_exist():
    router = read_repo_file("web-ui/src/router/index.ts")
    sidebar = read_repo_file("web-ui/src/components/layout/TheSidebar.vue")
    zh_messages = read_repo_file("web-ui/src/i18n/messages/zh-CN.ts")
    discovery_view = read_repo_file("web-ui/src/views/DiscoveryView.vue")
    discovery_api = read_repo_file("web-ui/src/api/discovery.ts")

    assert "path: 'discovery'" in router
    assert "DiscoveryView.vue" in router
    assert "to: '/discovery'" in sidebar
    assert "routes.discovery" in router
    assert "discovery: '挖掘词库'" in zh_messages
    assert "t('discovery.title')" in discovery_view
    assert "/api/ext/discovery/seed-keywords" in discovery_api
    assert "/api/ext/discovery/blacklist-keywords" in discovery_api
    assert "/api/ext/discovery/jobs/" in discovery_api
    assert "/sellers" in discovery_api
    assert "/pending-keywords" in discovery_api
    assert "/api/ext/discovery/config" in discovery_api
    assert "updateDiscoveryConfig" in discovery_api
    assert "DiscoverySellerList" in discovery_view
    assert "DiscoveryConfigPanel" in discovery_view


def test_discovery_frontend_polling_and_job_actions_are_consistent():
    discovery_view = read_repo_file("web-ui/src/views/DiscoveryView.vue")
    polling = read_repo_file("web-ui/src/composables/useDiscoveryJobPolling.ts")
    job_panel = read_repo_file("web-ui/src/components/discovery/DiscoveryJobPanel.vue")
    zh_extra = read_repo_file("web-ui/src/i18n/messages/zh-CN-extra.ts")

    assert "return status === 'running'" in polling
    assert "candidateGroups.value = []" in discovery_view
    assert "sellerGroups.value = []" in discovery_view
    assert "allPendingKeywords.value = []" in discovery_view
    assert "const pendingKeywords = computed(() => {" in discovery_view
    assert "selectedPendingKeywordIds.value = []" in discovery_view
    assert "jobPauseRequested" in discovery_view
    assert "jobStopRequested" in discovery_view
    assert "return job.status === 'running'" in job_panel
    assert "return job.status === 'queued' || job.status === 'completed' || job.status === 'failed'" in job_panel
    assert "emit('delete', job)" in job_panel
    assert "deleteDiscoveryJob" in discovery_view
    assert "isDiscoveryJobDeleteDialogOpen" in discovery_view
    assert "jobDeleted" in zh_extra
    assert "当前页/当前卖家处理完后生效" in zh_extra


def test_discovery_job_panel_create_form_handles_numeric_inputs_and_surfaces_errors():
    job_panel = read_repo_file("web-ui/src/components/discovery/DiscoveryJobPanel.vue")

    assert "import { toast } from '@/components/ui/toast'" in job_panel
    assert "function parseOptionalPositiveInt(value: string | number | null | undefined)" in job_panel
    assert "const trimmed = String(value).trim()" in job_panel
    assert "emit('create', payload)" in job_panel
    assert "resetCreateForm()" in job_panel
    assert "title: t('common.error')" in job_panel
    assert "variant: 'destructive'" in job_panel


def test_discovery_frontend_types_include_new_scoring_and_evidence_fields():
    discovery_types = read_repo_file("web-ui/src/types/discovery.d.ts")

    assert "seller_mining_source_score_min" in discovery_types
    assert "candidate_item_score_min" in discovery_types
    assert "candidate_seller_score_min" in discovery_types
    assert "runtime_summary" in discovery_types
    assert "weights" in discovery_types
    assert "levels" in discovery_types
    assert "bands" in discovery_types
    assert "score_mode: 'percent'" in discovery_types
    assert "export interface DiscoveryScoreBand" in discovery_types
    assert "reason_payload" in discovery_types
    assert "DiscoveryAIEvidence" in discovery_types
    assert "demand: number" in discovery_types
    assert "ai_request_fail_count" in discovery_types
    assert "ai_schema_invalid_count" in discovery_types
    assert "seller_ai_schema_invalid_count" in discovery_types
    assert "config_overrides_snapshot" in discovery_types
    assert "DiscoveryBlacklistSearchBehavior" not in discovery_types
    assert "DiscoveryBlacklistScoreBehavior" not in discovery_types


def test_discovery_frontend_config_panel_wires_global_config_save_and_reset():
    discovery_view = read_repo_file("web-ui/src/views/DiscoveryView.vue")
    discovery_panel = read_repo_file("web-ui/src/components/discovery/DiscoveryConfigPanel.vue")
    zh_extra = read_repo_file("web-ui/src/i18n/messages/zh-CN-extra.ts")

    assert "getDiscoveryConfig" in discovery_view
    assert "loadDiscoveryConfigState" in discovery_view
    assert "saveDiscoveryConfigForm" in discovery_view
    assert "resetDiscoveryConfigForm" in discovery_view
    assert "updateDiscoveryConfig" in discovery_view
    assert ":config=\"discoveryConfig\"" in discovery_view
    assert "candidate_item_score_min" in discovery_panel
    assert "seller_mining_source_score_min" in discovery_panel
    assert "candidate_seller_score_min" in discovery_panel
    assert "config.weights.item.wants" in discovery_panel
    assert "config.weights.seller.candidate_count" in discovery_panel
    assert "itemWeightsTotal" in discovery_panel
    assert "sellerWeightsTotal" in discovery_panel
    assert "isSaveDisabled" in discovery_panel
    assert "weightTotalAlert" in zh_extra
    assert "max_seller_items_to_scan" in discovery_panel
    assert "max_consecutive_failures" in discovery_panel
    assert "min_attempts_for_failure_rate" in discovery_panel
    assert "minAttemptsForFailureRate" in zh_extra
    assert "configSaved" in zh_extra


def test_discovery_frontend_files_do_not_reference_removed_item_scoring_fields():
    discovery_files = [
        read_repo_file("web-ui/src/types/discovery.d.ts"),
        read_repo_file("web-ui/src/views/DiscoveryView.vue"),
        read_repo_file("web-ui/src/api/discovery.ts"),
        read_repo_file("web-ui/src/components/discovery/DiscoverySellerList.vue"),
        read_repo_file("web-ui/src/components/discovery/DiscoveryCandidateList.vue"),
    ]
    combined = "\n".join(discovery_files)

    assert "has_high_value_keyword" not in combined
    assert "is_monitorable" not in combined
    assert "score_total_suggestion" not in combined
    assert "seller_specialization" not in combined


def test_discovery_candidate_list_renders_stage_filter_sections_and_hard_filter_reason():
    candidate_list = read_repo_file("web-ui/src/components/discovery/DiscoveryCandidateList.vue")
    zh_extra = read_repo_file("web-ui/src/i18n/messages/zh-CN-extra.ts")
    en_extra = read_repo_file("web-ui/src/i18n/messages/en-US-extra.ts")
    helper = read_repo_file("web-ui/src/lib/discoveryFilters.ts")

    assert "buildCandidateDiscoveryFilters" in candidate_list
    assert "candidate.item_url" in candidate_list
    assert 'as="a"' in candidate_list
    assert 'target="_blank"' in candidate_list
    assert 'rel="noopener noreferrer"' in candidate_list
    assert "openItem" in zh_extra
    assert "openItem" in en_extra
    assert "candidateFilters(candidate).stage1" in candidate_list
    assert "candidateFilters(candidate).stage2" in candidate_list
    assert "filterStatusClass(item.status)" in candidate_list
    assert "candidate.hard_filter_reason" in candidate_list
    assert "stage1Filters" in zh_extra
    assert "stage2Filters" in zh_extra
    assert "hardFilterReason" in zh_extra
    assert "score_threshold" in helper
    assert "seller_is_specialist" in helper
    assert "blacklist_matches" in helper


def test_discovery_blacklist_frontend_no_longer_exposes_behavior_controls():
    discovery_view = read_repo_file("web-ui/src/views/DiscoveryView.vue")
    discovery_api = read_repo_file("web-ui/src/api/discovery.ts")
    zh_extra = read_repo_file("web-ui/src/i18n/messages/zh-CN-extra.ts")

    assert "search_behavior" not in discovery_view
    assert "score_behavior" not in discovery_view
    assert "search_behavior" not in discovery_api
    assert "score_behavior" not in discovery_api
    assert "左侧紧邻否定表达" in zh_extra


def test_discovery_job_panel_surfaces_stage_summary_counts_and_grouped_reasons():
    job_panel = read_repo_file("web-ui/src/components/discovery/DiscoveryJobPanel.vue")

    assert "stage1_reject_count" in job_panel
    assert "score_reject_count" in job_panel
    assert "runtimeReasonsByGroup(job, 'stage1')" in job_panel
    assert "runtimeReasonsByGroup(job, 'stage2')" in job_panel
    assert "runtimeReasonsByGroup(job, 'score')" in job_panel
