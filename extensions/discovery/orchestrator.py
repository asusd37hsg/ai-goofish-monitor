"""Discovery job orchestrator."""
from __future__ import annotations

from collections.abc import Awaitable, Callable

from extensions.discovery.ai_errors import (
    DiscoveryAIEmptyResponseError,
    DiscoveryAIFailureThresholdExceededError,
    DiscoveryAIJSONParseError,
    DiscoveryAIRequestError,
    DiscoveryAISchemaError,
)
from extensions.discovery.classifier import DiscoveryStage1Classifier, DiscoveryStage1Context
from extensions.discovery.config import DiscoveryConfig
from extensions.discovery.models import DiscoveryCandidateItem, DiscoveryJob, DiscoveryJobStatus, DiscoverySeedKeyword, utc_now
from extensions.discovery.runtime import DiscoveryJobRuntimeState
from extensions.discovery.runtime_summary import (
    increment_runtime_counter,
    merge_runtime_summary,
    normalize_runtime_summary,
    record_reject_reason,
)
from extensions.discovery.seller_miner import DiscoverySellerMiner
from extensions.discovery.scorer import DiscoveryScorer
from extensions.discovery.store import DiscoveryStore
from extensions.discovery.types import DiscoveryAIBridgePort, DiscoveryCrawlerPort, DiscoveryStage1Decision
from src.services.goofish_runtime import (
    DiscoveryInvalidSearchPayloadError,
    DiscoveryLoginRequiredError,
    DiscoveryRiskControlError,
)


class DiscoveryOrchestrator:
    def __init__(
        self,
        *,
        store: DiscoveryStore,
        crawler: DiscoveryCrawlerPort,
        ai_bridge: DiscoveryAIBridgePort,
        classifier: DiscoveryStage1Classifier | None = None,
        scorer: DiscoveryScorer | None = None,
        seller_miner: DiscoverySellerMiner | None = None,
    ) -> None:
        self._store = store
        self._crawler = crawler
        self._ai_bridge = ai_bridge
        self._classifier = classifier or DiscoveryStage1Classifier()
        self._scorer = scorer or DiscoveryScorer()
        self._seller_miner = seller_miner or DiscoverySellerMiner(
            store=store,
            crawler=crawler,
            ai_bridge=ai_bridge,
            classifier=self._classifier,
            item_scorer=self._scorer,
        )

    async def run_job(
        self,
        *,
        job: DiscoveryJob,
        config: DiscoveryConfig,
        seed_keywords: list[DiscoverySeedKeyword],
        runtime_state: DiscoveryJobRuntimeState,
        on_job_updated: Callable[[DiscoveryJob], Awaitable[None]],
    ) -> DiscoveryJob:
        current_job = job.transition_to(DiscoveryJobStatus.RUNNING)
        current_job.seed_count = len(seed_keywords)
        runtime_summary = normalize_runtime_summary(current_job.runtime_summary)
        current_job.runtime_summary = runtime_summary
        await on_job_updated(current_job)
        ai_consecutive_failures = 0
        ai_total_attempts = 0
        ai_total_failures = 0
        try:
            await self._crawler.open()
            blacklist = self._store.list_blacklist_keywords(enabled=True)
            stage1_context = DiscoveryStage1Context(config=config, blacklist_keywords=blacklist)
            for seed in seed_keywords:
                per_seed_count = 0
                search_summary_delta = normalize_runtime_summary(None)
                try:
                    async for page in self._crawler.iter_search_pages(keyword=seed.keyword, max_pages=config.limits.pages_per_seed):
                        increment_runtime_counter(search_summary_delta, 'search_page_success_count')
                        if not page.items:
                            increment_runtime_counter(search_summary_delta, 'search_page_empty_count')
                        for item in page.items:
                            increment_runtime_counter(search_summary_delta, 'search_items_seen')
                            if per_seed_count >= config.limits.max_candidates_per_seed:
                                break
                            stage1_result = self._classifier.evaluate(item, stage1_context)
                            if stage1_result.decision == DiscoveryStage1Decision.REJECT:
                                increment_runtime_counter(search_summary_delta, 'stage1_reject_count')
                                record_reject_reason(search_summary_delta, 'stage1', stage1_result.reject_reason)
                                continue
                            try:
                                increment_runtime_counter(search_summary_delta, 'detail_fetch_attempt_count')
                                detail = await self._crawler.fetch_item_detail(item)
                                increment_runtime_counter(search_summary_delta, 'detail_fetch_success_count')
                            except Exception as exc:
                                increment_runtime_counter(search_summary_delta, 'detail_fetch_fail_count')
                                record_reject_reason(search_summary_delta, 'detail_fetch', str(exc))
                                continue
                            ai_reject_reason = None
                            try:
                                ai_result = await self._ai_bridge.evaluate_item(
                                    search_item=item,
                                    item_detail=detail,
                                    stage1_result=stage1_result,
                                )
                                ai_total_attempts += 1
                                if ai_consecutive_failures > 0:
                                    increment_runtime_counter(search_summary_delta, 'ai_retry_success_count')
                                ai_consecutive_failures = 0
                            except (DiscoveryAIRequestError, DiscoveryAIJSONParseError, DiscoveryAISchemaError) as exc:
                                ai_total_attempts += 1
                                ai_total_failures += 1
                                ai_consecutive_failures += 1
                                self._record_ai_runtime_failure(search_summary_delta, exc=exc)
                                increment_runtime_counter(search_summary_delta, 'ai_skipped_item_count')
                                self._assert_ai_failure_thresholds(
                                    config=config,
                                    total_attempts=ai_total_attempts,
                                    total_failures=ai_total_failures,
                                    consecutive_failures=ai_consecutive_failures,
                                )
                                continue
                            if ai_result.meta.get('repaired'):
                                increment_runtime_counter(search_summary_delta, 'ai_repair_success_count')
                                record_reject_reason(
                                    search_summary_delta,
                                    'ai_runtime',
                                    f"repaired fields: {','.join(str(v) for v in ai_result.meta.get('repair_fields', []))}",
                                )
                            if ai_result.hard_filter_reason:
                                ai_reject_reason = ai_result.hard_filter_reason
                            elif not ai_result.is_virtual:
                                ai_reject_reason = 'non-virtual item'
                            elif not ai_result.is_copyable:
                                ai_reject_reason = 'non-copyable item'
                            if ai_reject_reason is not None:
                                increment_runtime_counter(search_summary_delta, 'ai_reject_count')
                                record_reject_reason(search_summary_delta, 'ai', ai_reject_reason)
                            score_result = self._scorer.score(
                                search_item=item,
                                item_detail=detail,
                                stage1_result=stage1_result,
                                ai_result=ai_result,
                                config=config,
                            )
                            if not score_result.accepted:
                                if ai_reject_reason is None:
                                    increment_runtime_counter(search_summary_delta, 'score_reject_count')
                                    record_reject_reason(
                                        search_summary_delta,
                                        'score',
                                        score_result.hard_filter_reason or score_result.rejected_reason,
                                    )
                                continue
                            candidate = DiscoveryCandidateItem(
                                job_id=current_job.job_id,
                                group_name=current_job.group_name or current_job.job_name,
                                source_keyword=item.source_keyword,
                                source_type=item.source_type,
                                item_id=detail.item_id or item.item_id,
                                seller_id=detail.seller_id,
                                seller_nickname=detail.seller_nickname,
                                title=detail.title or item.title,
                                description=detail.description,
                                price=item.price,
                                price_text=item.price_text,
                                wants_count=detail.wants_count,
                                view_count=detail.view_count,
                                seller_feedback_count=detail.seller_feedback_count,
                                image_url=detail.image_url,
                                item_url=detail.item_url or item.item_url,
                                is_virtual=score_result.is_virtual,
                                is_copyable=score_result.is_copyable,
                                has_demand=score_result.has_demand,
                                price_pass=score_result.price_pass,
                                hard_filter_reason=score_result.hard_filter_reason,
                                score_total=score_result.score_total,
                                score_breakdown=score_result.score_breakdown,
                                summary=score_result.summary,
                                reason_payload=score_result.reason_payload,
                                raw_payload={
                                    'search_item': item.model_dump(mode='json'),
                                    'item_detail': detail.model_dump(mode='json'),
                                    'image_urls': detail.image_urls,
                                },
                            )
                            self._store.save_candidate(candidate)
                            per_seed_count += 1
                            increment_runtime_counter(search_summary_delta, 'accepted_count')
                except DiscoveryRiskControlError as exc:
                    increment_runtime_counter(search_summary_delta, 'search_risk_block_count')
                    record_reject_reason(search_summary_delta, 'search', f'search_risk_block: {exc}')
                    merge_runtime_summary(runtime_summary, search_summary_delta)
                    current_job = current_job.model_copy(
                        update={
                            'candidate_count': self._store.count_candidates(job_id=current_job.job_id),
                            'runtime_summary': runtime_summary,
                            'updated_at': utc_now(),
                        }
                    )
                    await on_job_updated(current_job)
                    raise
                except DiscoveryLoginRequiredError as exc:
                    increment_runtime_counter(search_summary_delta, 'search_login_redirect_count')
                    record_reject_reason(search_summary_delta, 'search', f'search_login_redirect: {exc}')
                    merge_runtime_summary(runtime_summary, search_summary_delta)
                    current_job = current_job.model_copy(
                        update={
                            'candidate_count': self._store.count_candidates(job_id=current_job.job_id),
                            'runtime_summary': runtime_summary,
                            'updated_at': utc_now(),
                        }
                    )
                    await on_job_updated(current_job)
                    raise
                except DiscoveryInvalidSearchPayloadError as exc:
                    increment_runtime_counter(search_summary_delta, 'search_invalid_payload_count')
                    record_reject_reason(search_summary_delta, 'search', f'search_invalid_payload: {exc}')
                    merge_runtime_summary(runtime_summary, search_summary_delta)
                    current_job = current_job.model_copy(
                        update={
                            'candidate_count': self._store.count_candidates(job_id=current_job.job_id),
                            'runtime_summary': runtime_summary,
                            'updated_at': utc_now(),
                        }
                    )
                    await on_job_updated(current_job)
                    raise
                else:
                    stop_reason_getter = getattr(self._crawler, 'take_last_search_stop_reason', None)
                    if callable(stop_reason_getter):
                        stop_reason = stop_reason_getter()
                        if stop_reason:
                            increment_runtime_counter(search_summary_delta, 'pagination_stop_count')
                            record_reject_reason(search_summary_delta, 'pagination', stop_reason)
                    merge_runtime_summary(runtime_summary, search_summary_delta)

                current_job = current_job.model_copy(
                    update={
                        'candidate_count': self._store.count_candidates(job_id=current_job.job_id),
                        'runtime_summary': runtime_summary,
                        'updated_at': utc_now(),
                    }
                )
                await on_job_updated(current_job)
                current_job, should_stop = await self._handle_runtime_boundary(
                    job=current_job,
                    runtime_state=runtime_state,
                    on_job_updated=on_job_updated,
                )
                if should_stop:
                    return current_job

            current_job = current_job.model_copy(
                update={
                    'candidate_count': self._store.count_candidates(job_id=current_job.job_id),
                    'runtime_summary': runtime_summary,
                    'updated_at': utc_now(),
                }
            )
            await on_job_updated(current_job)
            current_job, should_stop = await self._handle_runtime_boundary(
                job=current_job,
                runtime_state=runtime_state,
                on_job_updated=on_job_updated,
            )
            if should_stop:
                return current_job

            current_job = await self._seller_miner.expand_job_sellers(
                job=current_job,
                config=config,
                runtime_state=runtime_state,
                on_job_updated=on_job_updated,
            )
            runtime_summary = normalize_runtime_summary(current_job.runtime_summary)
            current_job.runtime_summary = runtime_summary
            current_job = current_job.model_copy(
                update={
                    'candidate_count': self._store.count_candidates(job_id=current_job.job_id),
                    'runtime_summary': runtime_summary,
                    'updated_at': utc_now(),
                }
            )
            await on_job_updated(current_job)
            current_job, should_stop = await self._handle_runtime_boundary(
                job=current_job,
                runtime_state=runtime_state,
                on_job_updated=on_job_updated,
            )
            if should_stop:
                return current_job

            current_job = current_job.transition_to(DiscoveryJobStatus.COMPLETED)
            current_job.candidate_count = self._store.count_candidates(job_id=current_job.job_id)
            current_job.runtime_summary = runtime_summary
            warning_message = self._build_ai_warning_message(
                runtime_summary=runtime_summary,
                max_items=config.ai.warning_error_message_max_items,
            )
            if warning_message:
                current_job.error_message = warning_message
            await on_job_updated(current_job)
            return current_job
        except Exception as exc:
            error_message = str(exc)
            if isinstance(exc, DiscoveryRiskControlError):
                error_message = f'discovery_search_risk_block: {exc}'
            elif isinstance(exc, DiscoveryLoginRequiredError):
                error_message = f'discovery_search_login_redirect: {exc}'
            elif isinstance(exc, DiscoveryInvalidSearchPayloadError):
                error_message = f'discovery_search_invalid_payload: {exc}'
            current_job = current_job.transition_to(DiscoveryJobStatus.FAILED, error_message=error_message)
            current_job.candidate_count = self._store.count_candidates(job_id=current_job.job_id)
            current_job.runtime_summary = runtime_summary
            await on_job_updated(current_job)
            raise
        finally:
            await self._crawler.close()

    @staticmethod
    def _record_ai_runtime_failure(summary: dict[str, object], *, exc: Exception) -> None:
        if isinstance(exc, DiscoveryAIJSONParseError):
            increment_runtime_counter(summary, 'ai_json_parse_fail_count')
        elif isinstance(exc, DiscoveryAISchemaError):
            increment_runtime_counter(summary, 'ai_schema_invalid_count')
        elif isinstance(exc, DiscoveryAIRequestError):
            if isinstance(exc, DiscoveryAIEmptyResponseError):
                increment_runtime_counter(summary, 'ai_empty_response_count')
            else:
                increment_runtime_counter(summary, 'ai_request_fail_count')
        else:
            increment_runtime_counter(summary, 'ai_request_fail_count')
        record_reject_reason(summary, 'ai_runtime', str(exc))

    @staticmethod
    def _assert_ai_failure_thresholds(
        *,
        config: DiscoveryConfig,
        total_attempts: int,
        total_failures: int,
        consecutive_failures: int,
    ) -> None:
        if consecutive_failures >= int(config.ai.max_consecutive_failures):
            raise DiscoveryAIFailureThresholdExceededError(
                f"discovery_ai_unavailable: consecutive_failures={consecutive_failures}, "
                f"threshold={config.ai.max_consecutive_failures}"
            )
        min_attempts_for_rate = int(config.ai.min_attempts_for_failure_rate)
        if total_attempts < min_attempts_for_rate:
            return
        if total_attempts <= 0:
            return
        failure_rate = (total_failures / total_attempts) * 100.0
        if failure_rate >= float(config.ai.max_failure_rate_percent):
            raise DiscoveryAIFailureThresholdExceededError(
                f"discovery_ai_unavailable: failure_rate={failure_rate:.2f}%, "
                f"threshold={config.ai.max_failure_rate_percent}%"
            )

    @staticmethod
    def _build_ai_warning_message(*, runtime_summary: dict[str, object], max_items: int) -> str | None:
        warning_keys = (
            'ai_request_fail_count',
            'ai_empty_response_count',
            'ai_json_parse_fail_count',
            'ai_schema_invalid_count',
            'ai_repair_success_count',
            'ai_skipped_item_count',
            'seller_ai_request_fail_count',
            'seller_ai_json_parse_fail_count',
            'seller_ai_schema_invalid_count',
            'seller_ai_repair_success_count',
            'seller_ai_skipped_item_count',
        )
        parts: list[str] = []
        for key in warning_keys:
            value = runtime_summary.get(key)
            if isinstance(value, int) and value > 0:
                parts.append(f'{key}={value}')
        if not parts:
            return None
        compact = "; ".join(parts[: max(1, int(max_items))])
        return f'completed_with_ai_warnings: {compact}'

    async def _handle_runtime_boundary(
        self,
        *,
        job: DiscoveryJob,
        runtime_state: DiscoveryJobRuntimeState,
        on_job_updated: Callable[[DiscoveryJob], Awaitable[None]],
    ) -> tuple[DiscoveryJob, bool]:
        current_job = job
        if runtime_state.stop_requested:
            current_job = current_job.transition_to(DiscoveryJobStatus.COMPLETED)
            current_job.error_message = 'stopped_by_user'
            await on_job_updated(current_job)
            return current_job, True
        if runtime_state.pause_requested:
            current_job = current_job.transition_to(DiscoveryJobStatus.PAUSED)
            await on_job_updated(current_job)
            await runtime_state.wait_until_resumed()
            if runtime_state.stop_requested:
                current_job = current_job.transition_to(DiscoveryJobStatus.COMPLETED)
                current_job.error_message = 'stopped_by_user'
                await on_job_updated(current_job)
                return current_job, True
            current_job = current_job.transition_to(DiscoveryJobStatus.RUNNING)
            current_job.paused_at = None
            await on_job_updated(current_job)
        return current_job, False
