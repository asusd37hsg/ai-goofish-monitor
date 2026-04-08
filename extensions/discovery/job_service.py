"""Discovery job application service."""
from __future__ import annotations

import asyncio
import hashlib
import uuid
from collections.abc import Callable
from copy import deepcopy
from typing import Any

from extensions.discovery.ai_errors import DiscoveryAIError
from extensions.discovery.ai_bridge import DiscoveryAIBridge
from extensions.discovery.config import DiscoveryConfig, load_discovery_config, migrate_discovery_config_payload
from extensions.discovery.crawler import DiscoveryCrawler
from extensions.discovery.models import DiscoveryJob, DiscoveryJobStatus, DiscoverySeedKeyword, utc_now
from extensions.discovery.orchestrator import DiscoveryOrchestrator
from extensions.discovery.runtime import DiscoveryJobRuntimeState, runtime_registry
from extensions.discovery.runtime_summary import increment_runtime_counter, new_runtime_summary, record_reject_reason
from extensions.discovery.store import DiscoveryStore
from src.failure_guard import FailureGuard
from src.rotation import RotationPool, load_state_files, parse_proxy_pool
from src.services.login_state_resolver import resolve_login_state_file
from src.services.goofish_runtime import DiscoveryLoginRequiredError, DiscoveryRiskControlError


RUNTIME_LOST_ERROR = "runtime_lost_after_restart"
DISCOVERY_FAILURE_GUARD = FailureGuard()


class DiscoveryJobService:
    def __init__(
        self,
        *,
        store: DiscoveryStore | None = None,
        config_loader: Callable[[], DiscoveryConfig] = load_discovery_config,
        crawler_factory: Callable[..., DiscoveryCrawler] | None = None,
        ai_bridge_factory: Callable[[], DiscoveryAIBridge] | None = None,
    ) -> None:
        self._store = store or DiscoveryStore()
        self._config_loader = config_loader
        self._crawler_factory = crawler_factory or DiscoveryCrawler
        self._ai_bridge_factory = ai_bridge_factory or DiscoveryAIBridge

    def create_job(self, *, name: str | None, config_overrides: dict[str, Any] | None = None) -> DiscoveryJob:
        config = self._merge_config(config_overrides)
        seed_keywords = self._list_enabled_seeds()
        job_name = (name or '').strip() or f"{config.groups.job_group_name_prefix}-{uuid.uuid4().hex[:8]}"
        job = DiscoveryJob(
            job_id=uuid.uuid4().hex,
            job_name=job_name,
            group_name=job_name,
            config_snapshot=config.model_dump(mode='json'),
            config_overrides_snapshot=deepcopy(config_overrides or {}),
            seed_keywords_snapshot=[seed.keyword for seed in seed_keywords],
            seed_count=len(seed_keywords),
        )
        return self._store.save_job(job)

    def list_jobs(self) -> list[DiscoveryJob]:
        return self._store.list_jobs()

    def reconcile_runtime_state(self) -> list[DiscoveryJob]:
        repaired: list[DiscoveryJob] = []
        stale_jobs = self._store.list_jobs_by_status(DiscoveryJobStatus.RUNNING, DiscoveryJobStatus.PAUSED)
        for job in stale_jobs:
            running = runtime_registry.peek(job.job_id)
            if running is not None and not running.task.done():
                continue
            repaired_job = job.transition_to(DiscoveryJobStatus.FAILED, error_message=RUNTIME_LOST_ERROR)
            repaired_job.paused_at = None
            repaired.append(self._store.save_job(repaired_job))
        return repaired

    def get_job(self, job_id: str) -> DiscoveryJob:
        job = self._store.get_job(job_id)
        if job is None:
            raise ValueError(f'Discovery job not found: {job_id}')
        return job

    def list_candidates(self, job_id: str):
        self.get_job(job_id)
        return self._store.list_candidates(job_id=job_id)

    def list_sellers(self, job_id: str):
        self.get_job(job_id)
        return self._store.list_sellers(job_id=job_id)

    async def start_job(self, job_id: str) -> DiscoveryJob:
        job = self.get_job(job_id)
        if job.status not in {DiscoveryJobStatus.QUEUED, DiscoveryJobStatus.PAUSED}:
            raise ValueError(f'Job cannot be started from status: {job.status}')
        running = await runtime_registry.get(job_id)
        if running is not None and not running.task.done():
            if job.status == DiscoveryJobStatus.PAUSED:
                running.state.request_resume()
                resumed = job.transition_to(DiscoveryJobStatus.RUNNING)
                resumed.paused_at = None
                return self._store.save_job(resumed)
            raise ValueError(f'Discovery job already running: {job_id}')

        if job.status == DiscoveryJobStatus.QUEUED:
            config = self._merge_config(job.config_overrides_snapshot)
            job = self._store.save_job(
                job.model_copy(
                    update={
                        "config_snapshot": config.model_dump(mode='json'),
                        "updated_at": utc_now(),
                    }
                )
            )
        else:
            config = DiscoveryConfig(**migrate_discovery_config_payload(job.config_snapshot))
            job = self._store.save_job(
                job.model_copy(
                    update={
                        "config_snapshot": config.model_dump(mode='json'),
                        "updated_at": utc_now(),
                    }
                )
            )
        seeds = self._list_enabled_seeds(job.seed_keywords_snapshot)
        if not seeds:
            return self._fail_job_startup(job, 'Discovery job has no enabled seed keywords.')

        try:
            state_path = self._resolve_startup_state_path(config)
        except Exception as exc:
            counter_key = None
            if isinstance(exc, DiscoveryRiskControlError):
                counter_key = 'startup_risk_block_count'
            elif isinstance(exc, DiscoveryLoginRequiredError):
                counter_key = 'startup_login_redirect_count'
            return self._fail_job_startup(
                job,
                str(exc),
                runtime_summary=self._build_startup_failure_summary(
                    group='startup',
                    reason=f'startup_resolution: {exc}',
                    counter_key=counter_key,
                ) if counter_key else None,
            )
        guard_task_key = self._guard_task_key(job=job, state_path=state_path)
        guard_decision = DISCOVERY_FAILURE_GUARD.should_skip_start(guard_task_key, cookie_path=state_path)
        if guard_decision.skip:
            return self._fail_job_startup(
                job,
                (
                    "discovery_paused_by_failure_guard: "
                    f"reason={guard_decision.reason}; "
                    f"paused_until={guard_decision.paused_until.isoformat() if guard_decision.paused_until else '-'}; "
                    f"guard_key={guard_task_key}"
                ),
                runtime_summary=self._build_startup_failure_summary(
                    group='startup',
                    reason=f'guard_block: {guard_decision.reason}',
                    counter_key='startup_guard_block_count',
                ),
            )

        rotation = self._build_rotation_runtime(config)
        crawler = self._create_crawler(
            state_path=state_path,
            config=config,
            selected_proxy=rotation['selected_proxy'],
        )
        try:
            crawler.startup_precheck()
        except Exception as exc:
            counter_key = None
            if isinstance(exc, DiscoveryRiskControlError):
                counter_key = 'startup_risk_block_count'
            elif isinstance(exc, DiscoveryLoginRequiredError):
                counter_key = 'startup_login_redirect_count'
            return self._fail_job_startup(
                job,
                str(exc),
                runtime_summary=self._build_startup_failure_summary(
                    group='startup',
                    reason=f'startup_precheck: {exc}',
                    counter_key=counter_key,
                ) if counter_key else None,
            )

        orchestrator = DiscoveryOrchestrator(
            store=self._store,
            crawler=crawler,
            ai_bridge=self._create_ai_bridge(config),
        )
        runtime_state = DiscoveryJobRuntimeState()

        async def persist(updated: DiscoveryJob) -> None:
            self._store.save_job(updated)

        async def runner() -> None:
            try:
                await orchestrator.run_job(
                    job=job,
                    config=config,
                    seed_keywords=seeds,
                    runtime_state=runtime_state,
                    on_job_updated=persist,
                )
                DISCOVERY_FAILURE_GUARD.record_success(guard_task_key)
            except Exception as exc:
                self._record_discovery_failure(guard_task_key, exc, cookie_path=state_path)
                print(f'[discovery] job {job_id} failed: {exc}')
            finally:
                await runtime_registry.unregister(job_id)

        task = asyncio.create_task(runner(), name=f'discovery-job-{job_id}')
        await runtime_registry.register(job_id, task, runtime_state)
        started_job = job.transition_to(DiscoveryJobStatus.RUNNING)
        return self._store.save_job(started_job)

    async def pause_job(self, job_id: str) -> DiscoveryJob:
        running = await runtime_registry.require(job_id)
        job = self.get_job(job_id)
        if job.status != DiscoveryJobStatus.RUNNING:
            raise ValueError(f'Job cannot be paused from status: {job.status}')
        running.state.request_pause()
        paused = job.transition_to(DiscoveryJobStatus.PAUSED)
        return self._store.save_job(paused)

    async def resume_job(self, job_id: str) -> DiscoveryJob:
        running = await runtime_registry.require(job_id)
        job = self.get_job(job_id)
        if job.status != DiscoveryJobStatus.PAUSED:
            raise ValueError(f'Job cannot be resumed from status: {job.status}')
        running.state.request_resume()
        resumed = job.transition_to(DiscoveryJobStatus.RUNNING)
        resumed.paused_at = None
        return self._store.save_job(resumed)

    async def stop_job(self, job_id: str) -> DiscoveryJob:
        running = await runtime_registry.require(job_id)
        job = self.get_job(job_id)
        if job.status not in {DiscoveryJobStatus.RUNNING, DiscoveryJobStatus.PAUSED}:
            raise ValueError(f'Job cannot be stopped from status: {job.status}')
        running.state.request_stop()
        stopped = job.model_copy(update={'updated_at': utc_now(), 'error_message': 'stop_requested'})
        return self._store.save_job(stopped)

    def _fail_job_startup(
        self,
        job: DiscoveryJob,
        message: str,
        *,
        runtime_summary: dict[str, Any] | None = None,
    ) -> DiscoveryJob:
        failed = job.transition_to(DiscoveryJobStatus.FAILED, error_message=message)
        failed.paused_at = None
        if runtime_summary is not None:
            failed.runtime_summary = runtime_summary
        return self._store.save_job(failed)

    async def delete_job(self, job_id: str) -> None:
        job = self.get_job(job_id)
        if job.status not in {
            DiscoveryJobStatus.QUEUED,
            DiscoveryJobStatus.COMPLETED,
            DiscoveryJobStatus.FAILED,
        }:
            raise ValueError(f'Job cannot be deleted from status: {job.status}')

        running = runtime_registry.peek(job_id)
        if running is not None and not running.task.done():
            raise ValueError(f'Discovery job is still running: {job_id}')

        if not self._store.delete_job(job_id):
            raise ValueError(f'Discovery job not found: {job_id}')
        await runtime_registry.unregister(job_id)

    def _merge_config(self, config_overrides: dict[str, Any] | None) -> DiscoveryConfig:
        config = self._config_loader()
        if not config_overrides:
            return config
        merged = config.model_dump(mode='json')
        _deep_merge(merged, config_overrides)
        return DiscoveryConfig(**migrate_discovery_config_payload(merged))

    def _list_enabled_seeds(self, snapshot_keywords: list[str] | None = None) -> list[DiscoverySeedKeyword]:
        seeds = self._store.list_seed_keywords(enabled=True)
        if snapshot_keywords:
            allowed = set(snapshot_keywords)
            seeds = [seed for seed in seeds if seed.keyword in allowed]
        return seeds

    def _resolve_startup_state_path(self, config: DiscoveryConfig) -> str:
        if config.rotation.account_enabled:
            state_pool = RotationPool(
                load_state_files(config.rotation.account_state_dir),
                config.rotation.account_blacklist_ttl_sec,
                'discovery-account',
            )
            selected_state = state_pool.pick_random()
            if selected_state is not None:
                return selected_state.value
        return resolve_login_state_file(state_dir=config.rotation.account_state_dir).path

    def _build_rotation_runtime(self, config: DiscoveryConfig) -> dict[str, str | None]:
        proxy_pool = RotationPool(
            parse_proxy_pool(config.rotation.proxy_pool),
            config.rotation.proxy_blacklist_ttl_sec,
            'discovery-proxy',
        )
        selected_proxy_item = proxy_pool.pick_random() if config.rotation.proxy_enabled else None
        return {
            'selected_proxy': selected_proxy_item.value if selected_proxy_item is not None else None,
        }

    def _create_crawler(self, *, state_path: str, config: DiscoveryConfig, selected_proxy: str | None):
        try:
            return self._crawler_factory(
                state_file=state_path,
                settings=config.crawler,
                proxy_server=selected_proxy,
                account_state_dir=config.rotation.account_state_dir,
            )
        except TypeError:
            return self._crawler_factory()

    def _create_ai_bridge(self, config: DiscoveryConfig):
        try:
            return self._ai_bridge_factory(settings=config.ai)
        except TypeError:
            return self._ai_bridge_factory()

    def _guard_task_key(self, *, job: DiscoveryJob, state_path: str | None) -> str:
        normalized = str(state_path or '').strip()
        seeds = sorted(str(seed).strip() for seed in (job.seed_keywords_snapshot or []) if str(seed).strip())
        seed_scope = '|'.join(seeds) or str(job.group_name or job.job_name or 'default').strip() or 'default'
        scope_hash = hashlib.sha1(seed_scope.encode('utf-8')).hexdigest()[:12]
        return f'discovery:{scope_hash}:{normalized or "default"}'

    def _record_discovery_failure(self, task_key: str, exc: Exception, *, cookie_path: str | None) -> None:
        if isinstance(exc, DiscoveryAIError):
            return
        reason = str(exc)
        min_failures_to_pause = None
        if isinstance(exc, FileNotFoundError):
            min_failures_to_pause = 1
        DISCOVERY_FAILURE_GUARD.record_failure(
            task_key,
            reason,
            cookie_path=cookie_path,
            min_failures_to_pause=min_failures_to_pause,
        )

    @staticmethod
    def _build_startup_failure_summary(
        *,
        group: str,
        reason: str,
        counter_key: str | None,
    ) -> dict[str, Any]:
        summary = new_runtime_summary()
        if counter_key:
            increment_runtime_counter(summary, counter_key)
        record_reject_reason(summary, group, reason)
        return summary


def _deep_merge(base: dict[str, Any], override: dict[str, Any]) -> None:
    for key, value in override.items():
        if isinstance(value, dict) and isinstance(base.get(key), dict):
            _deep_merge(base[key], value)
        else:
            base[key] = value
