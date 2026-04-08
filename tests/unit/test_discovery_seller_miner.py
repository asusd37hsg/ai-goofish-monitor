import asyncio
import shutil
import uuid
from pathlib import Path

import pytest

from extensions.discovery.config import DiscoveryConfig
from extensions.discovery.ai_errors import DiscoveryAISchemaError
from extensions.discovery.models import DiscoveryCandidateItem, DiscoveryCandidateSource, DiscoveryJob
from extensions.discovery.runtime import DiscoveryJobRuntimeState
from extensions.discovery.seller_miner import DiscoverySellerMiner
from extensions.discovery.store import DiscoveryStore
from extensions.discovery.types import (
    DiscoveryAIResult,
    DiscoveryItemDetail,
    DiscoverySearchItem,
    DiscoverySellerItem,
    DiscoverySellerProfile,
)


class FakeSellerCrawler:
    def __init__(self):
        self.fetch_calls: list[str] = []

    async def fetch_seller_profile(self, *, seller_id: str) -> DiscoverySellerProfile:
        self.fetch_calls.append(seller_id)
        return DiscoverySellerProfile(
            seller_id=seller_id,
            seller_nickname="seller-a",
            seller_url=f"https://www.goofish.com/personal?userId={seller_id}",
            feedback_count=5,
            introduction="卖家提供多种软件包",
            items=[
                DiscoverySellerItem(
                    item_id="seed-item",
                    title="Hashcat GUI 软件",
                    price=9.9,
                    price_text="9.9",
                    image_url="https://img.example/seed.jpg",
                    item_url="https://www.goofish.com/item?id=seed-item",
                ),
                DiscoverySellerItem(
                    item_id="expanded-item",
                    title="外贸邮箱软件 专业版",
                    price=19.9,
                    price_text="19.9",
                    image_url="https://img.example/expand.jpg",
                    item_url="https://www.goofish.com/item?id=expanded-item",
                ),
                DiscoverySellerItem(
                    item_id="rejected-item",
                    title="上门服务",
                    price=99,
                    price_text="99",
                    item_url="https://www.goofish.com/item?id=rejected-item",
                ),
                DiscoverySellerItem(
                    item_id="broken-item",
                    title="详情丢失的软件扩展商品",
                    price=19.9,
                    price_text="19.9",
                    item_url="https://www.goofish.com/item?id=broken-item",
                ),
                DiscoverySellerItem(
                    item_id="zero-feedback-item",
                    title="零评价软件扩展商品",
                    price=19.9,
                    price_text="19.9",
                    item_url="https://www.goofish.com/item?id=zero-feedback-item",
                ),
            ],
        )

    async def fetch_item_detail(self, item: DiscoverySearchItem):
        if item.item_id == "broken-item":
            raise RuntimeError("detail unavailable")
        wants = 120 if "软件" in item.title else 20
        views = 9000 if "软件" in item.title else 500
        feedback = 0 if item.item_id == "zero-feedback-item" else 5
        return DiscoveryItemDetail(
            item_id=item.item_id,
            title=item.title,
            description="卖家扩展详情",
            seller_id="seller-1",
            seller_nickname="seller-a",
            wants_count=wants,
            view_count=views,
            seller_feedback_count=feedback,
            image_url=item.image_url,
            image_urls=[item.image_url] if item.image_url else [],
            item_url=item.item_url,
        )


class ManyItemsSellerCrawler(FakeSellerCrawler):
    async def fetch_seller_profile(self, *, seller_id: str) -> DiscoverySellerProfile:
        self.fetch_calls.append(seller_id)
        items = []
        for index in range(12):
            items.append(
                DiscoverySellerItem(
                    item_id=f"expanded-item-{index}",
                    title=f"外贸邮箱软件 专业版 {index}",
                    price=19.9,
                    price_text="19.9",
                    image_url=f"https://img.example/expand-{index}.jpg",
                    item_url=f"https://www.goofish.com/item?id=expanded-item-{index}",
                )
            )
        return DiscoverySellerProfile(
            seller_id=seller_id,
            seller_nickname="seller-a",
            seller_url=f"https://www.goofish.com/personal?userId={seller_id}",
            feedback_count=5,
            introduction="卖家提供多种软件包",
            items=items,
        )


class FakeAIBridge:
    async def evaluate_item(self, *, search_item, item_detail, stage1_result):  # noqa: ARG002
        accepted = "软件" in search_item.title
        return DiscoveryAIResult(
            virtual_level='clear' if accepted else 'no',
            copyable_level='full' if accepted else 'no',
            evidence={
                'virtual': '标题包含软件' if accepted else '标题更像服务',
                'copyable': '描述可重复交付' if accepted else '服务无法重复交付',
            },
            summary="accepted" if accepted else "rejected",
            hard_filter_reason=None if accepted else "service",
        )


class AlwaysInvalidSellerAIBridge:
    async def evaluate_item(self, *, search_item, item_detail, stage1_result):  # noqa: ARG002
        raise DiscoveryAISchemaError("Discovery AI schema validation failed: missing summary")


class FlakySellerAIBridge:
    def __init__(self):
        self.calls = 0

    async def evaluate_item(self, *, search_item, item_detail, stage1_result):  # noqa: ARG002
        self.calls += 1
        if self.calls <= 3:
            raise DiscoveryAISchemaError("Discovery AI schema validation failed: missing summary")
        return DiscoveryAIResult(
            virtual_level='clear',
            copyable_level='full',
            evidence={
                'virtual': '标题包含软件',
                'copyable': '描述可重复交付',
            },
            summary="accepted",
            hard_filter_reason=None,
        )


def _build_workspace(name: str) -> Path:
    path = Path("tests/.tmp/discovery-seller-miner") / f"{name}-{uuid.uuid4().hex}"
    path.mkdir(parents=True, exist_ok=True)
    return path


async def _persist_job(store: DiscoveryStore, job: DiscoveryJob) -> None:
    store.save_job(job)


@pytest.mark.asyncio
async def test_seller_miner_expands_once_per_seller_and_updates_candidates():
    workspace = _build_workspace("expand")
    db_path = workspace / "app.sqlite3"
    store = DiscoveryStore(str(db_path))
    job = store.save_job(DiscoveryJob(job_id="job-1", job_name="job-1"))
    store.save_candidate(
        DiscoveryCandidateItem(
            job_id="job-1",
            group_name="job-1",
            source_type=DiscoveryCandidateSource.SEED_SEARCH,
            source_keyword="影视软件",
            item_id="seed-item",
            seller_id="seller-1",
            seller_nickname="seller-a",
            title="Hashcat GUI 软件",
            price=9.9,
            score_total=95,
            is_virtual=True,
        )
    )
    store.save_candidate(
        DiscoveryCandidateItem(
            job_id="job-1",
            group_name="job-1",
            source_type=DiscoveryCandidateSource.SEED_SEARCH,
            source_keyword="外贸软件",
            item_id="seed-item-2",
            seller_id="seller-1",
            seller_nickname="seller-a",
            title="外贸邮箱软件",
            price=18.8,
            score_total=92,
            is_virtual=True,
        )
    )

    crawler = FakeSellerCrawler()
    miner = DiscoverySellerMiner(
        store=store,
        crawler=crawler,
        ai_bridge=FakeAIBridge(),
    )

    updated_job = await miner.expand_job_sellers(
        job=job,
        config=DiscoveryConfig(),
        runtime_state=DiscoveryJobRuntimeState(),
        on_job_updated=lambda next_job: _persist_job(store, next_job),
    )

    sellers = store.list_sellers(job_id="job-1")
    candidates = store.list_candidates(job_id="job-1")

    assert crawler.fetch_calls == ["seller-1"]
    assert updated_job.seller_count == 1
    assert len(sellers) == 1
    assert any(candidate.source_type == "seller_expansion" for candidate in candidates)
    expanded = [candidate for candidate in candidates if candidate.source_type == "seller_expansion"]
    assert len(expanded) == 1
    assert expanded[0].source_seller_id == "seller-1"
    assert sellers[0].candidate_item_count == 3
    assert sellers[0].virtual_item_count == 3
    assert sellers[0].feedback_count == 5
    assert len(sellers[0].raw_payload["source_candidate_ids"]) == 2
    expanded_reason_payload = expanded[0].reason_payload
    assert expanded_reason_payload['ai']['evidence']['virtual'] == '标题包含软件'
    assert expanded_reason_payload['ai']['evidence']['copyable'] == '描述可重复交付'
    assert len(sellers[0].raw_payload["accepted_candidate_ids"]) == 3
    assert sellers[0].raw_payload["seller_item_count_expanded"] == 1
    assert sellers[0].raw_payload["virtual_inventory_share"] == 100.0

    runtime_summary = updated_job.runtime_summary
    assert runtime_summary["seller_items_seen"] >= 1
    assert runtime_summary["seller_accepted_count"] >= 1
    assert runtime_summary["seller_detail_fetch_fail_count"] >= 1
    assert runtime_summary["reject_reasons"]["seller_detail_fetch"]["detail unavailable"] >= 1

    shutil.rmtree(workspace, ignore_errors=True)


@pytest.mark.asyncio
async def test_seller_miner_respects_max_items_limit():
    workspace = _build_workspace("limit")
    db_path = workspace / "app.sqlite3"
    store = DiscoveryStore(str(db_path))
    job = store.save_job(DiscoveryJob(job_id="job-1", job_name="job-1"))
    store.save_candidate(
        DiscoveryCandidateItem(
            job_id="job-1",
            group_name="job-1",
            source_type=DiscoveryCandidateSource.SEED_SEARCH,
            source_keyword="影视软件",
            item_id="seed-item",
            seller_id="seller-1",
            seller_nickname="seller-a",
            title="Hashcat GUI 软件",
            price=9.9,
            score_total=95,
            is_virtual=True,
        )
    )

    crawler = FakeSellerCrawler()
    original_fetch = crawler.fetch_seller_profile

    async def fetch_limited_profile(*, seller_id: str) -> DiscoverySellerProfile:
        profile = await original_fetch(seller_id=seller_id)
        profile.items = [
            DiscoverySellerItem(
                item_id=f"expanded-{index}",
                title=f"外贸软件 {index}",
                price=9.9,
                price_text="9.9",
            )
            for index in range(10)
        ]
        return profile

    crawler.fetch_seller_profile = fetch_limited_profile  # type: ignore[method-assign]
    miner = DiscoverySellerMiner(store=store, crawler=crawler, ai_bridge=FakeAIBridge())

    await miner.expand_job_sellers(
        job=job,
        config=DiscoveryConfig(limits={"max_seller_items_to_scan": 3}),
        runtime_state=DiscoveryJobRuntimeState(),
        on_job_updated=lambda next_job: _persist_job(store, next_job),
    )

    expanded = [candidate for candidate in store.list_candidates(job_id="job-1") if candidate.source_type == "seller_expansion"]
    assert len(expanded) == 3
    shutil.rmtree(workspace, ignore_errors=True)


@pytest.mark.asyncio
async def test_seller_miner_only_uses_high_score_source_candidates():
    workspace = _build_workspace("source-threshold")
    db_path = workspace / "app.sqlite3"
    store = DiscoveryStore(str(db_path))
    job = store.save_job(DiscoveryJob(job_id="job-1", job_name="job-1"))
    store.save_candidate(
        DiscoveryCandidateItem(
            job_id="job-1",
            group_name="job-1",
            source_type=DiscoveryCandidateSource.SEED_SEARCH,
            source_keyword="影视软件",
            item_id="seed-item",
            seller_id="seller-1",
            seller_nickname="seller-a",
            title="Hashcat GUI 软件",
            price=9.9,
            score_total=89,
            is_virtual=True,
        )
    )

    crawler = FakeSellerCrawler()
    miner = DiscoverySellerMiner(store=store, crawler=crawler, ai_bridge=FakeAIBridge())

    updated_job = await miner.expand_job_sellers(
        job=job,
        config=DiscoveryConfig(),
        runtime_state=DiscoveryJobRuntimeState(),
        on_job_updated=lambda next_job: _persist_job(store, next_job),
    )

    assert updated_job.seller_count == 0
    assert store.list_sellers(job_id="job-1") == []
    assert crawler.fetch_calls == []
    shutil.rmtree(workspace, ignore_errors=True)


@pytest.mark.asyncio
async def test_seller_miner_uses_ninety_boundary_source_candidates():
    workspace = _build_workspace("source-threshold-ninety")
    db_path = workspace / "app.sqlite3"
    store = DiscoveryStore(str(db_path))
    job = store.save_job(DiscoveryJob(job_id="job-1", job_name="job-1"))
    store.save_candidate(
        DiscoveryCandidateItem(
            job_id="job-1",
            group_name="job-1",
            source_type=DiscoveryCandidateSource.SEED_SEARCH,
            source_keyword="影视软件",
            item_id="seed-item",
            seller_id="seller-1",
            seller_nickname="seller-a",
            title="Hashcat GUI 软件",
            price=9.9,
            score_total=90,
            is_virtual=True,
        )
    )

    crawler = FakeSellerCrawler()
    miner = DiscoverySellerMiner(store=store, crawler=crawler, ai_bridge=FakeAIBridge())
    await miner.expand_job_sellers(
        job=job,
        config=DiscoveryConfig(),
        runtime_state=DiscoveryJobRuntimeState(),
        on_job_updated=lambda next_job: _persist_job(store, next_job),
    )
    assert crawler.fetch_calls == ["seller-1"]
    shutil.rmtree(workspace, ignore_errors=True)


@pytest.mark.asyncio
async def test_seller_miner_mines_single_high_score_source_but_does_not_save_low_score_seller():
    workspace = _build_workspace("single-source-not-excellent")
    db_path = workspace / "app.sqlite3"
    store = DiscoveryStore(str(db_path))
    job = store.save_job(DiscoveryJob(job_id="job-1", job_name="job-1"))
    store.save_candidate(
        DiscoveryCandidateItem(
            job_id="job-1",
            group_name="job-1",
            source_type=DiscoveryCandidateSource.SEED_SEARCH,
            source_keyword="影视软件",
            item_id="seed-item",
            seller_id="seller-1",
            seller_nickname="seller-a",
            title="Hashcat GUI 软件",
            price=9.9,
            score_total=95,
            is_virtual=True,
        )
    )

    crawler = FakeSellerCrawler()
    miner = DiscoverySellerMiner(store=store, crawler=crawler, ai_bridge=FakeAIBridge())

    updated_job = await miner.expand_job_sellers(
        job=job,
        config=DiscoveryConfig(),
        runtime_state=DiscoveryJobRuntimeState(),
        on_job_updated=lambda next_job: _persist_job(store, next_job),
    )

    assert crawler.fetch_calls == ["seller-1"]
    assert updated_job.seller_count == 0
    assert store.list_sellers(job_id="job-1") == []

    expanded = [candidate for candidate in store.list_candidates(job_id="job-1") if candidate.source_type == "seller_expansion"]
    assert len(expanded) == 1
    shutil.rmtree(workspace, ignore_errors=True)


@pytest.mark.asyncio
async def test_seller_miner_skips_unaccepted_expanded_candidates_and_tracks_scan_counts():
    workspace = _build_workspace("expand-scan-count")
    db_path = workspace / "app.sqlite3"
    store = DiscoveryStore(str(db_path))
    job = store.save_job(DiscoveryJob(job_id="job-1", job_name="job-1"))
    store.save_candidate(
        DiscoveryCandidateItem(
            job_id="job-1",
            group_name="job-1",
            source_type=DiscoveryCandidateSource.SEED_SEARCH,
            source_keyword="影视软件",
            item_id="seed-item",
            seller_id="seller-1",
            seller_nickname="seller-a",
            title="Hashcat GUI 软件",
            price=9.9,
            score_total=95,
            is_virtual=True,
        )
    )
    store.save_candidate(
        DiscoveryCandidateItem(
            job_id="job-1",
            group_name="job-1",
            source_type=DiscoveryCandidateSource.SEED_SEARCH,
            source_keyword="影视软件",
            item_id="seed-item-2",
            seller_id="seller-1",
            seller_nickname="seller-a",
            title="Hashcat GUI 软件2",
            price=9.9,
            score_total=95,
            is_virtual=True,
        )
    )

    crawler = FakeSellerCrawler()
    miner = DiscoverySellerMiner(store=store, crawler=crawler, ai_bridge=FakeAIBridge())
    await miner.expand_job_sellers(
        job=job,
        config=DiscoveryConfig(),
        runtime_state=DiscoveryJobRuntimeState(),
        on_job_updated=lambda next_job: _persist_job(store, next_job),
    )

    sellers = store.list_sellers(job_id="job-1")
    assert len(sellers) == 1
    assert sellers[0].raw_payload["seller_item_count_scanned"] == 5
    assert sorted(sellers[0].raw_payload["accepted_candidate_ids"]) == [1, 2, 3]
    expanded = [candidate for candidate in store.list_candidates(job_id="job-1") if candidate.source_type == "seller_expansion"]
    assert [candidate.item_id for candidate in expanded] == ["expanded-item"]


@pytest.mark.asyncio
async def test_seller_miner_ai_schema_failures_are_recoverable():
    workspace = _build_workspace("seller-ai-schema-recoverable")
    db_path = workspace / "app.sqlite3"
    store = DiscoveryStore(str(db_path))
    job = store.save_job(DiscoveryJob(job_id="job-1", job_name="job-1"))
    store.save_candidate(
        DiscoveryCandidateItem(
            job_id="job-1",
            group_name="job-1",
            source_type=DiscoveryCandidateSource.SEED_SEARCH,
            source_keyword="影视软件",
            item_id="seed-item",
            seller_id="seller-1",
            seller_nickname="seller-a",
            title="Hashcat GUI 软件",
            price=9.9,
            score_total=95,
            is_virtual=True,
        )
    )

    crawler = FakeSellerCrawler()
    miner = DiscoverySellerMiner(store=store, crawler=crawler, ai_bridge=AlwaysInvalidSellerAIBridge())
    updated_job = await miner.expand_job_sellers(
        job=job,
        config=DiscoveryConfig(ai={"max_retries": 10, "max_consecutive_failures": 99, "max_failure_rate_percent": 100}),
        runtime_state=DiscoveryJobRuntimeState(),
        on_job_updated=lambda next_job: _persist_job(store, next_job),
    )

    assert updated_job.runtime_summary["seller_ai_schema_invalid_count"] >= 1
    assert updated_job.runtime_summary["seller_ai_skipped_item_count"] >= 1
    assert store.list_sellers(job_id="job-1") == []
    shutil.rmtree(workspace, ignore_errors=True)


@pytest.mark.asyncio
async def test_seller_miner_failure_rate_is_not_applied_before_min_attempts():
    workspace = _build_workspace("seller-ai-rate-min-attempts")
    db_path = workspace / "app.sqlite3"
    store = DiscoveryStore(str(db_path))
    job = store.save_job(DiscoveryJob(job_id="job-1", job_name="job-1"))
    store.save_candidate(
        DiscoveryCandidateItem(
            job_id="job-1",
            group_name="job-1",
            source_type=DiscoveryCandidateSource.SEED_SEARCH,
            source_keyword="影视软件",
            item_id="seed-item",
            seller_id="seller-1",
            seller_nickname="seller-a",
            title="Hashcat GUI 软件",
            price=9.9,
            score_total=95,
            is_virtual=True,
        )
    )

    crawler = FakeSellerCrawler()
    miner = DiscoverySellerMiner(store=store, crawler=crawler, ai_bridge=FlakySellerAIBridge())
    updated_job = await miner.expand_job_sellers(
        job=job,
        config=DiscoveryConfig(ai={"max_retries": 1, "max_consecutive_failures": 99, "min_attempts_for_failure_rate": 10, "max_failure_rate_percent": 35}),
        runtime_state=DiscoveryJobRuntimeState(),
        on_job_updated=lambda next_job: _persist_job(store, next_job),
    )

    assert updated_job.runtime_summary["seller_ai_schema_invalid_count"] >= 3
    assert updated_job.status != "failed"
    shutil.rmtree(workspace, ignore_errors=True)


@pytest.mark.asyncio
async def test_seller_miner_failure_rate_threshold_triggers_after_min_attempts():
    workspace = _build_workspace("seller-ai-rate-threshold")
    db_path = workspace / "app.sqlite3"
    store = DiscoveryStore(str(db_path))
    job = store.save_job(DiscoveryJob(job_id="job-1", job_name="job-1"))
    store.save_candidate(
        DiscoveryCandidateItem(
            job_id="job-1",
            group_name="job-1",
            source_type=DiscoveryCandidateSource.SEED_SEARCH,
            source_keyword="影视软件",
            item_id="seed-item",
            seller_id="seller-1",
            seller_nickname="seller-a",
            title="Hashcat GUI 软件",
            price=9.9,
            score_total=95,
            is_virtual=True,
        )
    )

    crawler = ManyItemsSellerCrawler()
    miner = DiscoverySellerMiner(store=store, crawler=crawler, ai_bridge=AlwaysInvalidSellerAIBridge())
    try:
        await miner.expand_job_sellers(
            job=job,
            config=DiscoveryConfig(
                ai={
                    "max_retries": 1,
                    "max_consecutive_failures": 99,
                    "min_attempts_for_failure_rate": 10,
                    "max_failure_rate_percent": 35,
                }
            ),
            runtime_state=DiscoveryJobRuntimeState(),
            on_job_updated=lambda next_job: _persist_job(store, next_job),
        )
    except Exception as exc:
        assert "seller_failure_rate=100.00%" in str(exc)
        shutil.rmtree(workspace, ignore_errors=True)
        return

    raise AssertionError("seller AI 在达到最小样本数后失败率超阈值应抛错")
