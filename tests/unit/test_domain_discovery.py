from extensions.discovery.config import DiscoveryConfig
from extensions.discovery.models import (
    DiscoveryBlacklistScoreBehavior,
    DiscoveryBlacklistSearchBehavior,
    DiscoveryBlacklistKeyword,
    DiscoveryCandidateItem,
    DiscoveryCandidateSeller,
    DiscoveryJob,
    DiscoveryJobStatus,
    DiscoveryPendingKeyword,
    DiscoverySeedKeyword,
)


def test_discovery_job_defaults_group_name_and_status():
    job = DiscoveryJob(
        job_id="job-001",
        job_name="discovery-001",
    )

    assert job.group_name == "discovery-001"
    assert job.status == DiscoveryJobStatus.QUEUED
    assert job.seed_count == 0
    assert job.runtime_summary["search_items_seen"] == 0
    assert job.config_overrides_snapshot == {}


def test_discovery_job_status_transition_flow():
    job = DiscoveryJob(
        job_id="job-001",
        job_name="discovery-001",
    )

    running = job.transition_to(DiscoveryJobStatus.RUNNING)
    paused = running.transition_to(DiscoveryJobStatus.PAUSED)
    resumed = paused.transition_to(DiscoveryJobStatus.RUNNING)
    completed = resumed.transition_to(DiscoveryJobStatus.COMPLETED)

    assert running.started_at is not None
    assert paused.paused_at is not None
    assert completed.finished_at is not None


def test_discovery_job_rejects_invalid_transition():
    job = DiscoveryJob(
        job_id="job-001",
        job_name="discovery-001",
    )

    try:
        job.transition_to(DiscoveryJobStatus.COMPLETED)
    except ValueError as exc:
        assert "cannot transition" in str(exc)
        return

    raise AssertionError("非法状态流转应抛错")


def test_discovery_keyword_records_normalize_keyword():
    seed = DiscoverySeedKeyword(keyword="  TV 软件包  ", group_name="默认种子")
    blacklist = DiscoveryBlacklistKeyword(keyword=" 激活码 ", group_name="默认排除词")
    pending = DiscoveryPendingKeyword(keyword=" 资料包 ", group_name="待审", job_id="job-1")

    assert seed.normalized_keyword == "tv 软件包"
    assert blacklist.normalized_keyword == "激活码"
    assert pending.normalized_keyword == "资料包"


def test_blacklist_keyword_supports_behavior_fields():
    blacklist = DiscoveryBlacklistKeyword(
        keyword="激活码",
        group_name="默认排除词",
        search_behavior=DiscoveryBlacklistSearchBehavior.DEPRIORITIZE,
        score_behavior=DiscoveryBlacklistScoreBehavior.PENALIZE,
    )

    assert blacklist.search_behavior == DiscoveryBlacklistSearchBehavior.DEPRIORITIZE
    assert blacklist.score_behavior == DiscoveryBlacklistScoreBehavior.PENALIZE


def test_discovery_models_accept_minimal_payloads():
    item = DiscoveryCandidateItem(
        job_id="job-1",
        group_name="job-1",
        title="影视软件合集",
    )
    seller = DiscoveryCandidateSeller(
        job_id="job-1",
        group_name="job-1",
        seller_id="seller-1",
    )

    assert item.record_status == "pending"
    assert seller.record_status == "pending"


def test_discovery_config_defaults_and_override():
    config = DiscoveryConfig()
    overridden = DiscoveryConfig(
        thresholds={
            "candidate_item_score_min": 80,
            "min_price": 5,
        },
        weights={
            "item": {"wants": 26},
            "seller": {"feedback_count": 12},
        },
        limits={
            "pages_per_seed": 2,
            "max_candidates_per_seed": 150,
        },
    )

    assert config.thresholds.candidate_item_score_min == 75
    assert config.thresholds.candidate_seller_score_min == 80
    assert config.thresholds.seller_mining_source_score_min == 90
    assert config.weights.item.virtual == 23
    assert config.weights.seller.candidate_count == 40
    assert len(config.bands.item.wants) == 4
    assert config.limits.pages_per_seed == 1
    assert overridden.thresholds.candidate_item_score_min == 80
    assert overridden.thresholds.min_price == 5
    assert overridden.weights.item.wants == 26
    assert overridden.weights.seller.feedback_count == 12
    assert overridden.limits.max_candidates_per_seed == 150
