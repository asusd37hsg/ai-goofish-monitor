import asyncio
import shutil
import uuid
from pathlib import Path

import pytest

from extensions.discovery.config import DiscoveryConfig
from extensions.discovery.ai_errors import DiscoveryAISchemaError
from extensions.discovery.job_service import DISCOVERY_FAILURE_GUARD, DiscoveryJobService, RUNTIME_LOST_ERROR
from extensions.discovery.models import DiscoveryJob, DiscoveryJobStatus, DiscoverySeedKeyword
from extensions.discovery.runtime import DiscoveryJobRuntimeState, runtime_registry
from extensions.discovery.store import DiscoveryStore
from src.services.login_state_resolver import resolve_login_state_file
from extensions.discovery.types import (
    DiscoveryAIResult,
    DiscoveryItemDetail,
    DiscoverySearchItem,
    DiscoverySearchPage,
    DiscoverySellerItem,
    DiscoverySellerProfile,
)


class FakeCrawler:
    def startup_precheck(self):
        return None

    async def open(self):
        return None

    async def close(self):
        return None

    async def iter_search_pages(self, *, keyword: str, max_pages: int):
        for page_index in range(1, max_pages + 1):
            yield DiscoverySearchPage(
                source_keyword=keyword,
                page_index=page_index,
                items=[
                    DiscoverySearchItem(
                        source_keyword=keyword,
                        page_index=page_index,
                        item_id=f'{keyword}-item-{page_index}',
                        title='Hashcat GUI 软件',
                        price=12.0,
                        price_text='¥12',
                        wants_count=0,
                        seller_nickname='seller-a',
                        item_url='https://www.goofish.com/item/1',
                    )
                ],
            )

    async def fetch_item_detail(self, item: DiscoverySearchItem):
        return DiscoveryItemDetail(
            item_id=item.item_id,
            title=item.title,
            description='可复制交付的软件包',
            seller_id='seller-1',
            seller_nickname='seller-a',
            wants_count=220,
            view_count=25000,
            seller_feedback_count=60,
            image_url='https://img.example/1.jpg',
            image_urls=['https://img.example/1.jpg'],
            item_url=item.item_url,
        )

    async def fetch_seller_profile(self, *, seller_id: str):
        return DiscoverySellerProfile(
            seller_id=seller_id,
            seller_nickname='seller-a',
            feedback_count=4,
            items=[
                DiscoverySellerItem(
                    item_id='seller-item-1',
                    title='外贸邮箱软件 专业版',
                    price=12.0,
                    price_text='¥12',
                    image_url='https://img.example/seller.jpg',
                    item_url='https://www.goofish.com/item?id=seller-item-1',
                )
            ],
        )


class MissingStateCrawler(FakeCrawler):
    def startup_precheck(self):
        raise FileNotFoundError('登录状态文件不存在: xianyu_state.json')


class OpenFailCrawler(FakeCrawler):
    async def open(self):
        raise FileNotFoundError('登录状态文件不存在: xianyu_state.json')


class ResolverAwareCrawler(FakeCrawler):
    last_resolved_path: str | None = None
    last_resolved_source: str | None = None

    def startup_precheck(self):
        resolved = resolve_login_state_file()
        ResolverAwareCrawler.last_resolved_path = resolved.path
        ResolverAwareCrawler.last_resolved_source = resolved.source
        return None


class FakeAIBridge:
    async def evaluate_item(self, *, search_item, item_detail, stage1_result):  # noqa: ARG002
        return DiscoveryAIResult(
            virtual_level='clear',
            copyable_level='full',
            evidence={
                'virtual': '标题和描述都指向软件包',
                'copyable': '描述说明可重复交付',
            },
            summary='高需求可复制虚拟商品',
            hard_filter_reason=None,
        )


class AlwaysInvalidAIBridge:
    async def evaluate_item(self, *, search_item, item_detail, stage1_result):  # noqa: ARG002
        raise DiscoveryAISchemaError('Discovery AI schema validation failed: missing summary')


class FlakyAIBridge:
    def __init__(self):
        self.calls = 0

    async def evaluate_item(self, *, search_item, item_detail, stage1_result):  # noqa: ARG002
        self.calls += 1
        if self.calls <= 3:
            raise DiscoveryAISchemaError('Discovery AI schema validation failed: missing summary')
        return DiscoveryAIResult(
            virtual_level='clear',
            copyable_level='full',
            evidence={
                'virtual': '标题和描述都指向软件包',
                'copyable': '描述说明可重复交付',
            },
            summary='高需求可复制虚拟商品',
            hard_filter_reason=None,
        )


def _build_workspace(name: str) -> Path:
    path = Path('tests/.tmp/discovery-job-service') / f'{name}-{uuid.uuid4().hex}'
    path.mkdir(parents=True, exist_ok=True)
    return path


@pytest.fixture(autouse=True)
def isolate_discovery_failure_guard():
    original_path = DISCOVERY_FAILURE_GUARD.path
    guard_dir = Path('tests/.tmp/discovery-failure-guard') / uuid.uuid4().hex
    guard_dir.mkdir(parents=True, exist_ok=True)
    DISCOVERY_FAILURE_GUARD.path = str(guard_dir / 'guard.json')
    try:
        yield
    finally:
        DISCOVERY_FAILURE_GUARD.path = original_path
        shutil.rmtree(guard_dir.parent, ignore_errors=True)


@pytest.mark.asyncio
async def test_job_service_create_start_and_list_candidates():
    workspace = _build_workspace('job-flow')
    db_path = workspace / 'app.sqlite3'
    store = DiscoveryStore(str(db_path))
    store.save_seed_keyword(DiscoverySeedKeyword(keyword='外贸邮箱软件', group_name='默认种子', enabled=True))
    service = DiscoveryJobService(
        store=store,
        config_loader=lambda: DiscoveryConfig(),
        crawler_factory=FakeCrawler,
        ai_bridge_factory=FakeAIBridge,
    )
    job = service.create_job(name='job-1')
    started = await service.start_job(job.job_id)
    assert started.status == 'running'
    await asyncio.sleep(0.2)
    loaded = service.get_job(job.job_id)
    assert loaded.status in {'completed', 'running'}
    candidates = service.list_candidates(job.job_id)
    assert len(candidates) >= 1
    sellers = service.list_sellers(job.job_id)
    assert sellers == []
    loaded = service.get_job(job.job_id)
    assert loaded.runtime_summary["search_items_seen"] >= 1
    assert loaded.runtime_summary["accepted_count"] >= 1
    assert loaded.runtime_summary["stage1_reject_count"] == 0
    assert candidates[0].score_breakdown == {
        'wants': 32.0,
        'virtual': 18.0,
        'copyable': 18.0,
        'views': 14.0,
        'price': 10.8,
    }
    assert candidates[0].reason_payload['ai']['evidence']['virtual'] == '标题和描述都指向软件包'
    assert candidates[0].reason_payload['ai']['evidence']['copyable'] == '描述说明可重复交付'
    shutil.rmtree(workspace, ignore_errors=True)


@pytest.mark.asyncio
async def test_job_service_create_persists_config_override_snapshot():
    workspace = _build_workspace('job-config-overrides')
    db_path = workspace / 'app.sqlite3'
    store = DiscoveryStore(str(db_path))
    store.save_seed_keyword(DiscoverySeedKeyword(keyword='外贸邮箱软件', group_name='默认种子', enabled=True))
    service = DiscoveryJobService(
        store=store,
        config_loader=lambda: DiscoveryConfig(),
        crawler_factory=FakeCrawler,
        ai_bridge_factory=FakeAIBridge,
    )

    job = service.create_job(
        name='job-config-overrides',
        config_overrides={'limits': {'pages_per_seed': 3, 'max_candidates_per_seed': 9}},
    )

    loaded = service.get_job(job.job_id)
    assert loaded.config_overrides_snapshot == {'limits': {'pages_per_seed': 3, 'max_candidates_per_seed': 9}}
    assert loaded.config_snapshot['limits']['pages_per_seed'] == 3
    assert loaded.config_snapshot['limits']['max_candidates_per_seed'] == 9
    shutil.rmtree(workspace, ignore_errors=True)


@pytest.mark.asyncio
async def test_start_job_refreshes_queued_job_snapshot_from_latest_global_config_plus_overrides():
    workspace = _build_workspace('job-refresh-config-on-start')
    db_path = workspace / 'app.sqlite3'
    store = DiscoveryStore(str(db_path))
    store.save_seed_keyword(DiscoverySeedKeyword(keyword='外贸邮箱软件', group_name='默认种子', enabled=True))

    current_config = DiscoveryConfig(
        thresholds={'candidate_item_score_min': 75, 'candidate_seller_score_min': 80, 'seller_mining_source_score_min': 90},
        limits={'pages_per_seed': 1, 'max_candidates_per_seed': 100, 'max_seller_items_to_scan': 50},
    )

    def load_current_config():
        return current_config

    service = DiscoveryJobService(
        store=store,
        config_loader=load_current_config,
        crawler_factory=FakeCrawler,
        ai_bridge_factory=FakeAIBridge,
    )

    job = service.create_job(
        name='job-refresh-config-on-start',
        config_overrides={'limits': {'pages_per_seed': 5, 'max_candidates_per_seed': 7}},
    )
    created = service.get_job(job.job_id)
    assert created.config_snapshot['thresholds']['candidate_item_score_min'] == 75
    assert created.config_snapshot['limits']['pages_per_seed'] == 5
    assert created.config_snapshot['limits']['max_candidates_per_seed'] == 7

    current_config = DiscoveryConfig(
        thresholds={'candidate_item_score_min': 88, 'candidate_seller_score_min': 84, 'seller_mining_source_score_min': 92},
        limits={'pages_per_seed': 2, 'max_candidates_per_seed': 20, 'max_seller_items_to_scan': 99},
    )

    started = await service.start_job(job.job_id)
    assert started.status == 'running'
    refreshed = service.get_job(job.job_id)
    assert refreshed.config_snapshot['thresholds']['candidate_item_score_min'] == 88
    assert refreshed.config_snapshot['thresholds']['candidate_seller_score_min'] == 84
    assert refreshed.config_snapshot['thresholds']['seller_mining_source_score_min'] == 92
    assert refreshed.config_snapshot['limits']['pages_per_seed'] == 5
    assert refreshed.config_snapshot['limits']['max_candidates_per_seed'] == 7
    assert refreshed.config_snapshot['limits']['max_seller_items_to_scan'] == 99
    await asyncio.sleep(0.2)
    shutil.rmtree(workspace, ignore_errors=True)


@pytest.mark.asyncio
async def test_resume_job_keeps_existing_snapshot_without_reloading_global_config():
    workspace = _build_workspace('job-resume-keeps-config')
    db_path = workspace / 'app.sqlite3'
    store = DiscoveryStore(str(db_path))
    store.save_seed_keyword(DiscoverySeedKeyword(keyword='外贸邮箱软件', group_name='默认种子', enabled=True))

    current_config = DiscoveryConfig(thresholds={'candidate_item_score_min': 76})

    def load_current_config():
        return current_config

    service = DiscoveryJobService(
        store=store,
        config_loader=load_current_config,
        crawler_factory=FakeCrawler,
        ai_bridge_factory=FakeAIBridge,
    )

    class SlowCrawler(FakeCrawler):
        async def iter_search_pages(self, *, keyword: str, max_pages: int):
            for page_index in range(1, max_pages + 1):
                yield DiscoverySearchPage(
                    source_keyword=keyword,
                    page_index=page_index,
                    items=[
                        DiscoverySearchItem(
                            source_keyword=keyword,
                            page_index=page_index,
                            item_id=f'{keyword}-slow-{page_index}',
                            title='Hashcat GUI 软件',
                            price=12.0,
                            price_text='¥12',
                            wants_count=0,
                            seller_nickname='seller-a',
                            item_url='https://www.goofish.com/item/slow',
                        )
                    ],
                )
                await asyncio.sleep(0.2)

    job = service.create_job(name='job-resume-keeps-config')
    service._crawler_factory = SlowCrawler
    await service.start_job(job.job_id)
    await asyncio.sleep(0.05)
    paused = await service.pause_job(job.job_id)
    assert paused.status == 'paused'
    before_resume = service.get_job(job.job_id)
    assert before_resume.config_snapshot['thresholds']['candidate_item_score_min'] == 76

    current_config = DiscoveryConfig(thresholds={'candidate_item_score_min': 92})
    resumed = await service.resume_job(job.job_id)
    assert resumed.status == 'running'
    after_resume = service.get_job(job.job_id)
    assert after_resume.config_snapshot['thresholds']['candidate_item_score_min'] == 76
    await runtime_registry.unregister(job.job_id)
    shutil.rmtree(workspace, ignore_errors=True)


@pytest.mark.asyncio
async def test_start_job_migrates_percent_snapshot_without_rescaling_scores():
    workspace = _build_workspace('job-percent-snapshot-no-rescale')
    db_path = workspace / 'app.sqlite3'
    store = DiscoveryStore(str(db_path))
    store.save_seed_keyword(DiscoverySeedKeyword(keyword='外贸邮箱软件', group_name='默认种子', enabled=True))

    percent_snapshot = DiscoveryConfig().model_dump(mode='json')
    percent_snapshot.pop('score_mode', None)

    job = store.save_job(
        DiscoveryJob(
            job_id=uuid.uuid4().hex,
            job_name='job-percent-snapshot-no-rescale',
            group_name='job-percent-snapshot-no-rescale',
            status=DiscoveryJobStatus.PAUSED,
            seed_keywords_snapshot=['外贸邮箱软件'],
            seed_count=1,
            config_snapshot=percent_snapshot,
        )
    )

    service = DiscoveryJobService(
        store=store,
        config_loader=lambda: DiscoveryConfig(),
        crawler_factory=FakeCrawler,
        ai_bridge_factory=FakeAIBridge,
    )

    started = await service.start_job(job.job_id)
    assert started.status == 'running'
    refreshed = service.get_job(job.job_id)
    price_bands = refreshed.config_snapshot['bands']['item']['price']
    assert price_bands[0]['score'] == 20.0
    assert price_bands[1]['score'] == 60.0
    assert price_bands[2]['score'] == 100.0
    await asyncio.sleep(0.2)
    shutil.rmtree(workspace, ignore_errors=True)


@pytest.mark.asyncio
async def test_start_job_repairs_known_broken_all_hundred_price_snapshot():
    workspace = _build_workspace('job-repair-broken-price-snapshot')
    db_path = workspace / 'app.sqlite3'
    store = DiscoveryStore(str(db_path))
    store.save_seed_keyword(DiscoverySeedKeyword(keyword='外贸邮箱软件', group_name='默认种子', enabled=True))

    percent_snapshot = DiscoveryConfig().model_dump(mode='json')
    percent_snapshot['bands']['item']['price'] = [
        {"min": 2.01, "max": 9.99, "score": 100.0},
        {"min": 10.0, "max": 19.99, "score": 100.0},
        {"min": 20.0, "max": 49.99, "score": 100.0},
        {"min": 50.0, "max": 99.99, "score": 100.0},
        {"min": 100.0, "max": None, "score": 100.0},
    ]

    job = store.save_job(
        DiscoveryJob(
            job_id=uuid.uuid4().hex,
            job_name='job-repair-broken-price-snapshot',
            group_name='job-repair-broken-price-snapshot',
            status=DiscoveryJobStatus.PAUSED,
            seed_keywords_snapshot=['外贸邮箱软件'],
            seed_count=1,
            config_snapshot=percent_snapshot,
        )
    )

    service = DiscoveryJobService(
        store=store,
        config_loader=lambda: DiscoveryConfig(),
        crawler_factory=FakeCrawler,
        ai_bridge_factory=FakeAIBridge,
    )

    started = await service.start_job(job.job_id)
    assert started.status == 'running'
    refreshed = service.get_job(job.job_id)
    price_bands = refreshed.config_snapshot['bands']['item']['price']
    assert [band['score'] for band in price_bands] == [20.0, 60.0, 100.0, 70.0, 40.0]
    await asyncio.sleep(0.2)
    shutil.rmtree(workspace, ignore_errors=True)


@pytest.mark.asyncio
async def test_job_service_does_not_filter_out_low_search_wants_when_detail_is_valid():
    workspace = _build_workspace('job-low-search-wants')
    db_path = workspace / 'app.sqlite3'
    store = DiscoveryStore(str(db_path))
    store.save_seed_keyword(DiscoverySeedKeyword(keyword='外贸邮箱软件', group_name='默认种子', enabled=True))
    service = DiscoveryJobService(
        store=store,
        config_loader=lambda: DiscoveryConfig(),
        crawler_factory=FakeCrawler,
        ai_bridge_factory=FakeAIBridge,
    )
    job = service.create_job(name='job-low-search-wants')
    await service.start_job(job.job_id)
    await asyncio.sleep(0.2)
    loaded = service.get_job(job.job_id)
    candidates = service.list_candidates(job.job_id)
    assert loaded.runtime_summary["stage1_reject_count"] == 0
    assert loaded.runtime_summary["detail_fetch_attempt_count"] >= 1
    assert len(candidates) >= 1
    shutil.rmtree(workspace, ignore_errors=True)


class MissingMetricsCrawler(FakeCrawler):
    async def fetch_item_detail(self, item: DiscoverySearchItem):
        return DiscoveryItemDetail(
            item_id=item.item_id,
            title=item.title,
            description='详情缺少关键指标',
            seller_id='seller-1',
            seller_nickname='seller-a',
            wants_count=None,
            view_count=None,
            seller_feedback_count=None,
            image_url='https://img.example/1.jpg',
            image_urls=['https://img.example/1.jpg'],
            item_url=item.item_url,
        )


@pytest.mark.asyncio
async def test_job_service_runtime_summary_exposes_zero_result_reject_reasons():
    workspace = _build_workspace('job-zero-summary')
    db_path = workspace / 'app.sqlite3'
    store = DiscoveryStore(str(db_path))
    store.save_seed_keyword(DiscoverySeedKeyword(keyword='外贸邮箱软件', group_name='默认种子', enabled=True))
    service = DiscoveryJobService(
        store=store,
        config_loader=lambda: DiscoveryConfig(),
        crawler_factory=MissingMetricsCrawler,
        ai_bridge_factory=FakeAIBridge,
    )
    job = service.create_job(name='job-zero-summary')
    started = await service.start_job(job.job_id)
    assert started.status == 'running'
    await asyncio.sleep(0.2)
    loaded = service.get_job(job.job_id)
    assert loaded.status in {'completed', 'running'}
    assert service.list_candidates(job.job_id) == []
    assert loaded.runtime_summary["search_items_seen"] >= 1
    assert loaded.runtime_summary["score_reject_count"] >= 1
    assert loaded.runtime_summary["reject_reasons"]["score"]["missing wants"] >= 1
    shutil.rmtree(workspace, ignore_errors=True)


@pytest.mark.asyncio
async def test_job_service_ai_schema_failures_are_recoverable_and_not_failed():
    workspace = _build_workspace('job-ai-schema-recoverable')
    db_path = workspace / 'app.sqlite3'
    store = DiscoveryStore(str(db_path))
    store.save_seed_keyword(DiscoverySeedKeyword(keyword='外贸邮箱软件', group_name='默认种子', enabled=True))
    service = DiscoveryJobService(
        store=store,
        config_loader=lambda: DiscoveryConfig(ai={"max_retries": 1, "max_consecutive_failures": 99, "max_failure_rate_percent": 100}),
        crawler_factory=FakeCrawler,
        ai_bridge_factory=AlwaysInvalidAIBridge,
    )
    job = service.create_job(name='job-ai-schema-recoverable')
    started = await service.start_job(job.job_id)
    assert started.status == 'running'
    await asyncio.sleep(0.2)
    loaded = service.get_job(job.job_id)
    assert loaded.status in {'completed', 'running'}
    assert loaded.runtime_summary["ai_schema_invalid_count"] >= 1
    assert loaded.runtime_summary["ai_skipped_item_count"] >= 1
    if loaded.status == 'completed':
        assert (loaded.error_message or '').startswith('completed_with_ai_warnings:')
    shutil.rmtree(workspace, ignore_errors=True)


@pytest.mark.asyncio
async def test_reconcile_runtime_state_marks_stale_running_job_as_failed():
    workspace = _build_workspace('job-reconcile-running')
    db_path = workspace / 'app.sqlite3'
    store = DiscoveryStore(str(db_path))
    service = DiscoveryJobService(
        store=store,
        config_loader=lambda: DiscoveryConfig(),
        crawler_factory=FakeCrawler,
        ai_bridge_factory=FakeAIBridge,
    )
    job = service.create_job(name='job-reconcile-running')
    running_job = store.save_job(job.transition_to(DiscoveryJobStatus.RUNNING))

    repaired = service.reconcile_runtime_state()

    assert len(repaired) == 1
    repaired_job = service.get_job(running_job.job_id)
    assert repaired_job.status == 'failed'
    assert repaired_job.error_message == RUNTIME_LOST_ERROR
    assert repaired_job.finished_at is not None
    shutil.rmtree(workspace, ignore_errors=True)


@pytest.mark.asyncio
async def test_reconcile_runtime_state_marks_stale_paused_job_as_failed():
    workspace = _build_workspace('job-reconcile-paused')
    db_path = workspace / 'app.sqlite3'
    store = DiscoveryStore(str(db_path))
    service = DiscoveryJobService(
        store=store,
        config_loader=lambda: DiscoveryConfig(),
        crawler_factory=FakeCrawler,
        ai_bridge_factory=FakeAIBridge,
    )
    job = service.create_job(name='job-reconcile-paused')
    paused_job = store.save_job(job.transition_to(DiscoveryJobStatus.RUNNING).transition_to(DiscoveryJobStatus.PAUSED))

    repaired = service.reconcile_runtime_state()

    assert len(repaired) == 1
    repaired_job = service.get_job(paused_job.job_id)
    assert repaired_job.status == 'failed'
    assert repaired_job.error_message == RUNTIME_LOST_ERROR
    assert repaired_job.paused_at is None
    shutil.rmtree(workspace, ignore_errors=True)


@pytest.mark.asyncio
async def test_reconcile_runtime_state_keeps_registered_running_job():
    workspace = _build_workspace('job-reconcile-active')
    db_path = workspace / 'app.sqlite3'
    store = DiscoveryStore(str(db_path))
    service = DiscoveryJobService(
        store=store,
        config_loader=lambda: DiscoveryConfig(),
        crawler_factory=FakeCrawler,
        ai_bridge_factory=FakeAIBridge,
    )
    job = service.create_job(name='job-reconcile-active')
    running_job = store.save_job(job.transition_to(DiscoveryJobStatus.RUNNING))

    runtime_state = DiscoveryJobRuntimeState()
    task = asyncio.create_task(asyncio.sleep(5))
    await runtime_registry.register(running_job.job_id, task, runtime_state)
    try:
        repaired = service.reconcile_runtime_state()
        assert repaired == []
        loaded = service.get_job(running_job.job_id)
        assert loaded.status == 'running'
    finally:
        task.cancel()
        try:
            await task
        except asyncio.CancelledError:
            pass
        await runtime_registry.unregister(running_job.job_id)
        shutil.rmtree(workspace, ignore_errors=True)


@pytest.mark.asyncio
async def test_delete_job_allows_queued_completed_and_failed_jobs():
    workspace = _build_workspace('job-delete-allowed')
    db_path = workspace / 'app.sqlite3'
    store = DiscoveryStore(str(db_path))
    service = DiscoveryJobService(
        store=store,
        config_loader=lambda: DiscoveryConfig(),
        crawler_factory=FakeCrawler,
        ai_bridge_factory=FakeAIBridge,
    )

    queued_job = service.create_job(name='job-delete-queued')
    await service.delete_job(queued_job.job_id)
    assert store.get_job(queued_job.job_id) is None

    completed_job = service.create_job(name='job-delete-completed')
    store.save_job(completed_job.transition_to(DiscoveryJobStatus.RUNNING))
    store.save_job(completed_job.transition_to(DiscoveryJobStatus.RUNNING).transition_to(DiscoveryJobStatus.COMPLETED))
    await service.delete_job(completed_job.job_id)
    assert store.get_job(completed_job.job_id) is None

    failed_job = service.create_job(name='job-delete-failed')
    store.save_job(failed_job.transition_to(DiscoveryJobStatus.RUNNING))
    store.save_job(failed_job.transition_to(DiscoveryJobStatus.RUNNING).transition_to(DiscoveryJobStatus.FAILED))
    await service.delete_job(failed_job.job_id)
    assert store.get_job(failed_job.job_id) is None

    shutil.rmtree(workspace, ignore_errors=True)


@pytest.mark.asyncio
async def test_delete_job_rejects_running_and_paused_jobs():
    workspace = _build_workspace('job-delete-reject')
    db_path = workspace / 'app.sqlite3'
    store = DiscoveryStore(str(db_path))
    service = DiscoveryJobService(
        store=store,
        config_loader=lambda: DiscoveryConfig(),
        crawler_factory=FakeCrawler,
        ai_bridge_factory=FakeAIBridge,
    )

    running_job = service.create_job(name='job-delete-running')
    store.save_job(running_job.transition_to(DiscoveryJobStatus.RUNNING))
    runtime_state = DiscoveryJobRuntimeState()
    task = asyncio.create_task(asyncio.sleep(5))
    await runtime_registry.register(running_job.job_id, task, runtime_state)
    try:
        with pytest.raises(ValueError, match='cannot be deleted'):
            await service.delete_job(running_job.job_id)
    finally:
        task.cancel()
        try:
            await task
        except asyncio.CancelledError:
            pass
        await runtime_registry.unregister(running_job.job_id)

    paused_job = service.create_job(name='job-delete-paused')
    store.save_job(paused_job.transition_to(DiscoveryJobStatus.RUNNING).transition_to(DiscoveryJobStatus.PAUSED))
    with pytest.raises(ValueError, match='cannot be deleted'):
        await service.delete_job(paused_job.job_id)

    shutil.rmtree(workspace, ignore_errors=True)


@pytest.mark.asyncio
async def test_start_job_marks_failed_when_startup_precheck_fails():
    workspace = _build_workspace('job-start-precheck-fail')
    db_path = workspace / 'app.sqlite3'
    store = DiscoveryStore(str(db_path))
    store.save_seed_keyword(DiscoverySeedKeyword(keyword='外贸邮箱软件', group_name='默认种子', enabled=True))
    service = DiscoveryJobService(
        store=store,
        config_loader=lambda: DiscoveryConfig(),
        crawler_factory=MissingStateCrawler,
        ai_bridge_factory=FakeAIBridge,
    )

    job = service.create_job(name='job-precheck-fail')
    started = await service.start_job(job.job_id)

    assert started.status == 'failed'
    assert '登录状态文件不存在' in str(started.error_message)
    assert started.finished_at is not None
    assert runtime_registry.peek(job.job_id) is None
    shutil.rmtree(workspace, ignore_errors=True)


@pytest.mark.asyncio
async def test_start_job_prefers_state_dir_when_root_missing(tmp_path, monkeypatch):
    workspace = _build_workspace('job-fallback-state-dir')
    db_path = workspace / 'app.sqlite3'
    store = DiscoveryStore(str(db_path))
    store.save_seed_keyword(DiscoverySeedKeyword(keyword='外贸邮箱软件', group_name='默认种子', enabled=True))

    state_dir = tmp_path / 'state'
    state_dir.mkdir()
    fallback_state = state_dir / 'acc.json'
    fallback_state.write_text('{}', encoding='utf-8')
    monkeypatch.setenv('ACCOUNT_STATE_DIR', str(state_dir))
    monkeypatch.setenv('STATE_FILE', 'nonexistent.json')
    ResolverAwareCrawler.last_resolved_path = None
    ResolverAwareCrawler.last_resolved_source = None

    service = DiscoveryJobService(
        store=store,
        config_loader=lambda: DiscoveryConfig(),
        crawler_factory=ResolverAwareCrawler,
        ai_bridge_factory=FakeAIBridge,
    )

    job = service.create_job(name='job-state-dir')
    started = await service.start_job(job.job_id)

    assert started.status in {'running', 'completed'}
    assert runtime_registry.peek(job.job_id) is not None
    assert ResolverAwareCrawler.last_resolved_path == str(fallback_state)
    assert ResolverAwareCrawler.last_resolved_source == 'state_dir'
    await asyncio.sleep(0.1)
    await runtime_registry.unregister(job.job_id)
    shutil.rmtree(workspace, ignore_errors=True)


@pytest.mark.asyncio
async def test_start_job_marks_failed_when_orchestrator_open_fails():
    workspace = _build_workspace('job-open-fail')
    db_path = workspace / 'app.sqlite3'
    store = DiscoveryStore(str(db_path))
    store.save_seed_keyword(DiscoverySeedKeyword(keyword='外贸邮箱软件', group_name='默认种子', enabled=True))
    service = DiscoveryJobService(
        store=store,
        config_loader=lambda: DiscoveryConfig(),
        crawler_factory=OpenFailCrawler,
        ai_bridge_factory=FakeAIBridge,
    )

    job = service.create_job(name='job-open-fail')
    started = await service.start_job(job.job_id)
    assert started.status == 'running'

    await asyncio.sleep(0.2)
    loaded = service.get_job(job.job_id)
    assert loaded.status == 'failed'
    assert '登录状态文件不存在' in str(loaded.error_message)
    assert loaded.finished_at is not None
    assert runtime_registry.peek(job.job_id) is None
    shutil.rmtree(workspace, ignore_errors=True)


@pytest.mark.asyncio
async def test_start_job_marks_failed_when_no_enabled_seed_keywords():
    workspace = _build_workspace('job-no-seed')
    db_path = workspace / 'app.sqlite3'
    store = DiscoveryStore(str(db_path))
    service = DiscoveryJobService(
        store=store,
        config_loader=lambda: DiscoveryConfig(),
        crawler_factory=FakeCrawler,
        ai_bridge_factory=FakeAIBridge,
    )

    job = service.create_job(name='job-no-seed')
    started = await service.start_job(job.job_id)

    assert started.status == 'failed'
    assert 'no enabled seed keywords' in str(started.error_message)
    assert started.finished_at is not None
    assert runtime_registry.peek(job.job_id) is None
    shutil.rmtree(workspace, ignore_errors=True)





class InvalidPayloadCrawler(FakeCrawler):
    async def iter_search_pages(self, *, keyword: str, max_pages: int):
        from src.services.goofish_runtime import DiscoveryInvalidSearchPayloadError
        raise DiscoveryInvalidSearchPayloadError('ret=SUCCESS::调用成功; redirect_url=-; has_next_page=unknown; next_page=unknown; missing resultList')
        if False:
            yield None


@pytest.mark.asyncio
async def test_job_service_runtime_summary_records_invalid_payload_failures():
    workspace = _build_workspace('job-invalid-payload')
    db_path = workspace / 'app.sqlite3'
    store = DiscoveryStore(str(db_path))
    store.save_seed_keyword(DiscoverySeedKeyword(keyword='外贸邮箱软件', group_name='默认种子', enabled=True))
    service = DiscoveryJobService(
        store=store,
        config_loader=lambda: DiscoveryConfig(),
        crawler_factory=InvalidPayloadCrawler,
        ai_bridge_factory=FakeAIBridge,
    )

    job = service.create_job(name='job-invalid-payload')
    started = await service.start_job(job.job_id)
    assert started.status == 'running'

    await asyncio.sleep(0.2)
    loaded = service.get_job(job.job_id)
    assert loaded.status == 'failed'
    assert loaded.runtime_summary['search_invalid_payload_count'] >= 1
    assert any('missing resultList' in reason for reason in loaded.runtime_summary['reject_reasons']['search'])
    shutil.rmtree(workspace, ignore_errors=True)


@pytest.mark.asyncio
async def test_job_service_ai_failure_threshold_marks_job_failed():
    workspace = _build_workspace('job-ai-threshold-fail')
    db_path = workspace / 'app.sqlite3'
    store = DiscoveryStore(str(db_path))
    store.save_seed_keyword(DiscoverySeedKeyword(keyword='外贸邮箱软件', group_name='默认种子', enabled=True))
    service = DiscoveryJobService(
        store=store,
        config_loader=lambda: DiscoveryConfig(ai={"max_retries": 1, "max_consecutive_failures": 1, "max_failure_rate_percent": 100}),
        crawler_factory=FakeCrawler,
        ai_bridge_factory=AlwaysInvalidAIBridge,
    )

    job = service.create_job(name='job-ai-threshold-fail')
    started = await service.start_job(job.job_id)
    assert started.status == 'running'
    await asyncio.sleep(0.2)
    loaded = service.get_job(job.job_id)
    assert loaded.status == 'failed'
    assert (loaded.error_message or '').startswith('discovery_ai_unavailable:')
    shutil.rmtree(workspace, ignore_errors=True)


@pytest.mark.asyncio
async def test_job_service_ai_failure_rate_threshold_uses_min_attempts_gate():
    workspace = _build_workspace('job-ai-rate-threshold-gate')
    db_path = workspace / 'app.sqlite3'
    store = DiscoveryStore(str(db_path))
    for keyword in [f'外贸邮箱软件-{index}' for index in range(10)]:
        store.save_seed_keyword(DiscoverySeedKeyword(keyword=keyword, group_name='默认种子', enabled=True))

    service = DiscoveryJobService(
        store=store,
        config_loader=lambda: DiscoveryConfig(
            ai={
                "max_retries": 1,
                "max_consecutive_failures": 99,
                "min_attempts_for_failure_rate": 10,
                "max_failure_rate_percent": 35,
            }
        ),
        crawler_factory=FakeCrawler,
        ai_bridge_factory=AlwaysInvalidAIBridge,
    )

    job = service.create_job(name='job-ai-rate-threshold-gate')
    started = await service.start_job(job.job_id)
    assert started.status == 'running'
    await asyncio.sleep(0.2)
    loaded = service.get_job(job.job_id)
    assert loaded.status == 'failed'
    assert (loaded.error_message or '').startswith('discovery_ai_unavailable: failure_rate=')
    shutil.rmtree(workspace, ignore_errors=True)


@pytest.mark.asyncio
async def test_job_service_ai_failure_rate_is_not_applied_before_min_attempts():
    workspace = _build_workspace('job-ai-rate-min-attempts')
    db_path = workspace / 'app.sqlite3'
    store = DiscoveryStore(str(db_path))
    for keyword in ['外贸邮箱软件', '数字商品教程', '采集脚本模板', '游戏素材合集']:
        store.save_seed_keyword(DiscoverySeedKeyword(keyword=keyword, group_name='默认种子', enabled=True))
    service = DiscoveryJobService(
        store=store,
        config_loader=lambda: DiscoveryConfig(
            ai={
                "max_retries": 1,
                "max_consecutive_failures": 99,
                "min_attempts_for_failure_rate": 10,
                "max_failure_rate_percent": 35,
            }
        ),
        crawler_factory=FakeCrawler,
        ai_bridge_factory=FlakyAIBridge,
    )

    job = service.create_job(name='job-ai-rate-min-attempts')
    started = await service.start_job(job.job_id)
    assert started.status == 'running'
    await asyncio.sleep(0.2)
    loaded = service.get_job(job.job_id)
    assert loaded.status in {'completed', 'running'}
    assert loaded.runtime_summary["ai_schema_invalid_count"] >= 3
    assert (loaded.error_message or '').startswith('completed_with_ai_warnings:') or loaded.status == 'running'
    shutil.rmtree(workspace, ignore_errors=True)


class RiskBlockCrawler(FakeCrawler):
    async def iter_search_pages(self, *, keyword: str, max_pages: int):
        from src.services.goofish_runtime import DiscoveryRiskControlError
        raise DiscoveryRiskControlError('RGV587_ERROR::SM::blocked')
        if False:
            yield None


class MiddlewareRiskCrawler(FakeCrawler):
    async def iter_search_pages(self, *, keyword: str, max_pages: int):
        from src.services.goofish_runtime import DiscoveryRiskControlError
        raise DiscoveryRiskControlError('J_MIDDLEWARE_FRAME_WIDGET')
        if False:
            yield None


@pytest.mark.asyncio
async def test_job_service_runtime_summary_records_search_risk_failures():
    workspace = _build_workspace('job-risk-payload')
    db_path = workspace / 'app.sqlite3'
    store = DiscoveryStore(str(db_path))
    store.save_seed_keyword(DiscoverySeedKeyword(keyword='外贸邮箱软件', group_name='默认种子', enabled=True))
    service = DiscoveryJobService(
        store=store,
        config_loader=lambda: DiscoveryConfig(),
        crawler_factory=RiskBlockCrawler,
        ai_bridge_factory=FakeAIBridge,
    )

    job = service.create_job(name='job-risk-payload')
    started = await service.start_job(job.job_id)
    assert started.status == 'running'

    await asyncio.sleep(0.2)
    loaded = service.get_job(job.job_id)
    assert loaded.status == 'failed'
    assert (loaded.error_message or '').startswith('discovery_search_risk_block:')
    assert loaded.runtime_summary['search_risk_block_count'] >= 1
    assert any('search_risk_block:' in reason for reason in loaded.runtime_summary['reject_reasons']['search'])
    shutil.rmtree(workspace, ignore_errors=True)


class InvalidPayloadStopCrawler(FakeCrawler):
    async def iter_search_pages(self, *, keyword: str, max_pages: int):
        self._last_search_stop_reason = 'search_invalid_payload'
        yield DiscoverySearchPage(source_keyword=keyword, page_index=1, items=[], raw_payload={})

    def take_last_search_stop_reason(self):
        reason = getattr(self, '_last_search_stop_reason', None)
        self._last_search_stop_reason = None
        return reason


@pytest.mark.asyncio
async def test_job_service_records_pagination_stop_reason_from_crawler():
    workspace = _build_workspace('job-pagination-stop')
    db_path = workspace / 'app.sqlite3'
    store = DiscoveryStore(str(db_path))
    store.save_seed_keyword(DiscoverySeedKeyword(keyword='外贸邮箱软件', group_name='默认种子', enabled=True))
    service = DiscoveryJobService(
        store=store,
        config_loader=lambda: DiscoveryConfig(),
        crawler_factory=InvalidPayloadStopCrawler,
        ai_bridge_factory=FakeAIBridge,
    )

    job = service.create_job(name='job-pagination-stop')
    await service.start_job(job.job_id)
    await asyncio.sleep(0.2)
    loaded = service.get_job(job.job_id)

    assert loaded.runtime_summary['pagination_stop_count'] == 1
    assert loaded.runtime_summary['reject_reasons']['pagination']['search_invalid_payload'] == 1
    shutil.rmtree(workspace, ignore_errors=True)


@pytest.mark.asyncio
async def test_job_service_failure_guard_blocks_repeated_discovery_failures(tmp_path):
    guard_path = tmp_path / 'discovery-guard.json'
    workspace = _build_workspace('job-failure-guard')
    db_path = workspace / 'app.sqlite3'
    store = DiscoveryStore(str(db_path))
    store.save_seed_keyword(DiscoverySeedKeyword(keyword='外贸邮箱软件', group_name='默认种子', enabled=True))

    original_path = DISCOVERY_FAILURE_GUARD.path
    original_threshold = DISCOVERY_FAILURE_GUARD.threshold
    original_pause = DISCOVERY_FAILURE_GUARD.pause_seconds
    DISCOVERY_FAILURE_GUARD.path = str(guard_path)
    DISCOVERY_FAILURE_GUARD.threshold = 1
    DISCOVERY_FAILURE_GUARD.pause_seconds = 3600
    try:
        service = DiscoveryJobService(
            store=store,
            config_loader=lambda: DiscoveryConfig(),
            crawler_factory=RiskBlockCrawler,
            ai_bridge_factory=FakeAIBridge,
        )
        job1 = service.create_job(name='job-failure-guard')
        started = await service.start_job(job1.job_id)
        assert started.status == 'running'
        await asyncio.sleep(0.2)
        failed = service.get_job(job1.job_id)
        assert failed.status == 'failed'

        job2 = service.create_job(name='job-failure-guard')
        blocked = await service.start_job(job2.job_id)
        assert blocked.status == 'failed'
        assert 'discovery_paused_by_failure_guard' in (blocked.error_message or '')
        assert blocked.started_at is None
        assert blocked.runtime_summary['startup_guard_block_count'] == 1
        assert blocked.runtime_summary['reject_reasons']['startup']['guard_block: RGV587_ERROR::SM::blocked'] == 1
    finally:
        DISCOVERY_FAILURE_GUARD.path = original_path
        DISCOVERY_FAILURE_GUARD.threshold = original_threshold
        DISCOVERY_FAILURE_GUARD.pause_seconds = original_pause
        shutil.rmtree(workspace, ignore_errors=True)


@pytest.mark.asyncio
async def test_job_service_failure_guard_does_not_block_different_seed_scope_on_same_state(tmp_path):
    guard_path = tmp_path / 'discovery-guard-scope.json'
    workspace = _build_workspace('job-failure-guard-scope')
    db_path = workspace / 'app.sqlite3'
    store = DiscoveryStore(str(db_path))
    store.save_seed_keyword(DiscoverySeedKeyword(keyword='关键词A', group_name='默认种子', enabled=True))

    original_path = DISCOVERY_FAILURE_GUARD.path
    original_threshold = DISCOVERY_FAILURE_GUARD.threshold
    original_pause = DISCOVERY_FAILURE_GUARD.pause_seconds
    DISCOVERY_FAILURE_GUARD.path = str(guard_path)
    DISCOVERY_FAILURE_GUARD.threshold = 1
    DISCOVERY_FAILURE_GUARD.pause_seconds = 3600
    try:
        risk_service = DiscoveryJobService(
            store=store,
            config_loader=lambda: DiscoveryConfig(),
            crawler_factory=MiddlewareRiskCrawler,
            ai_bridge_factory=FakeAIBridge,
        )
        job1 = risk_service.create_job(name='job-risk-a')
        started1 = await risk_service.start_job(job1.job_id)
        assert started1.status == 'running'
        await asyncio.sleep(0.2)
        failed1 = risk_service.get_job(job1.job_id)
        assert failed1.status == 'failed'
        assert (failed1.error_message or '').startswith('discovery_search_risk_block:')

        store.save_seed_keyword(DiscoverySeedKeyword(keyword='关键词B', group_name='默认种子', enabled=True))
        success_service = DiscoveryJobService(
            store=store,
            config_loader=lambda: DiscoveryConfig(),
            crawler_factory=FakeCrawler,
            ai_bridge_factory=FakeAIBridge,
        )
        job2 = success_service.create_job(name='job-success-b')
        started2 = await success_service.start_job(job2.job_id)
        assert started2.status == 'running'
        await asyncio.sleep(0.2)
        loaded2 = success_service.get_job(job2.job_id)
        assert loaded2.status in {'completed', 'running'}
        assert 'discovery_paused_by_failure_guard' not in (loaded2.error_message or '')
    finally:
        DISCOVERY_FAILURE_GUARD.path = original_path
        DISCOVERY_FAILURE_GUARD.threshold = original_threshold
        DISCOVERY_FAILURE_GUARD.pause_seconds = original_pause
        shutil.rmtree(workspace, ignore_errors=True)


@pytest.mark.asyncio
async def test_job_service_ai_failure_does_not_feed_failure_guard(tmp_path):
    guard_path = tmp_path / 'discovery-guard-ai.json'
    workspace = _build_workspace('job-failure-guard-ai')
    db_path = workspace / 'app.sqlite3'
    store = DiscoveryStore(str(db_path))
    store.save_seed_keyword(DiscoverySeedKeyword(keyword='外贸邮箱软件', group_name='默认种子', enabled=True))

    original_path = DISCOVERY_FAILURE_GUARD.path
    original_threshold = DISCOVERY_FAILURE_GUARD.threshold
    original_pause = DISCOVERY_FAILURE_GUARD.pause_seconds
    DISCOVERY_FAILURE_GUARD.path = str(guard_path)
    DISCOVERY_FAILURE_GUARD.threshold = 1
    DISCOVERY_FAILURE_GUARD.pause_seconds = 3600
    try:
        service = DiscoveryJobService(
            store=store,
            config_loader=lambda: DiscoveryConfig(ai={"max_retries": 1, "max_consecutive_failures": 1, "max_failure_rate_percent": 100}),
            crawler_factory=FakeCrawler,
            ai_bridge_factory=AlwaysInvalidAIBridge,
        )
        job1 = service.create_job(name='job-ai-failure-1')
        await service.start_job(job1.job_id)
        await asyncio.sleep(0.2)
        loaded1 = service.get_job(job1.job_id)
        assert loaded1.status == 'failed'
        assert (loaded1.error_message or '').startswith('discovery_ai_unavailable:')

        job2 = service.create_job(name='job-ai-failure-2')
        started2 = await service.start_job(job2.job_id)
        assert started2.status == 'running'
        await asyncio.sleep(0.2)
        loaded2 = service.get_job(job2.job_id)
        assert loaded2.status == 'failed'
        assert 'discovery_paused_by_failure_guard' not in (loaded2.error_message or '')
    finally:
        DISCOVERY_FAILURE_GUARD.path = original_path
        DISCOVERY_FAILURE_GUARD.threshold = original_threshold
        DISCOVERY_FAILURE_GUARD.pause_seconds = original_pause
        shutil.rmtree(workspace, ignore_errors=True)
