"""Seller expansion stage for discovery."""
from __future__ import annotations

from collections.abc import Awaitable, Callable
from typing import Any

from extensions.discovery.classifier import DiscoveryStage1Classifier, DiscoveryStage1Context
from extensions.discovery.config import DiscoveryConfig
from extensions.discovery.models import (
    DiscoveryCandidateItem,
    DiscoveryCandidateSeller,
    DiscoveryCandidateSource,
    DiscoveryJob,
    utc_now,
)
from extensions.discovery.runtime import DiscoveryJobRuntimeState
from extensions.discovery.seller_scorer import DiscoverySellerScorer
from extensions.discovery.store import DiscoveryStore
from extensions.discovery.runtime_summary import increment_runtime_counter, normalize_runtime_summary, record_reject_reason
from extensions.discovery.types import (
    DiscoveryAIBridgePort,
    DiscoveryCrawlerPort,
    DiscoveryItemDetail,
    DiscoverySearchItem,
    DiscoverySellerItem,
    DiscoverySellerProfile,
)


def _seller_item_to_search_item(
    seller_item: DiscoverySellerItem,
    *,
    source_keyword: str,
    seller_nickname: str | None,
    page_index: int,
) -> DiscoverySearchItem:
    return DiscoverySearchItem(
        source_type=DiscoveryCandidateSource.SELLER_EXPANSION,
        source_keyword=source_keyword,
        page_index=page_index,
        item_id=seller_item.item_id,
        title=seller_item.title,
        price=seller_item.price,
        price_text=seller_item.price_text,
        wants_count=None,
        seller_nickname=seller_nickname,
        item_url=seller_item.item_url,
        image_url=seller_item.image_url,
        raw_payload=seller_item.raw_payload,
    )


class DiscoverySellerMiner:
    def __init__(
        self,
        *,
        store: DiscoveryStore,
        crawler: DiscoveryCrawlerPort,
        ai_bridge: DiscoveryAIBridgePort,
        classifier: DiscoveryStage1Classifier | None = None,
        item_scorer=None,
        seller_scorer: DiscoverySellerScorer | None = None,
    ) -> None:
        from extensions.discovery.scorer import DiscoveryScorer

        self._store = store
        self._crawler = crawler
        self._ai_bridge = ai_bridge
        self._classifier = classifier or DiscoveryStage1Classifier()
        self._item_scorer = item_scorer or DiscoveryScorer()
        self._seller_scorer = seller_scorer or DiscoverySellerScorer()

    async def expand_job_sellers(
        self,
        *,
        job: DiscoveryJob,
        config: DiscoveryConfig,
        runtime_state: DiscoveryJobRuntimeState,
        on_job_updated: Callable[[DiscoveryJob], Awaitable[None]],
    ) -> DiscoveryJob:
        runtime_summary = normalize_runtime_summary(job.runtime_summary)
        candidates = [
            candidate
            for candidate in self._store.list_candidates(job_id=job.job_id)
            if float(candidate.score_total or 0.0) >= config.thresholds.seller_mining_source_score_min
        ]
        seller_candidates: dict[str, list[DiscoveryCandidateItem]] = {}
        for candidate in candidates:
            if candidate.seller_id:
                seller_candidates.setdefault(candidate.seller_id, []).append(candidate)

        if not seller_candidates:
            return job.model_copy(update={"runtime_summary": runtime_summary})

        blacklist = self._store.list_blacklist_keywords(enabled=True)
        stage1_context = DiscoveryStage1Context(config=config, blacklist_keywords=blacklist)

        seller_count = 0
        for seller_id, source_candidates in seller_candidates.items():
            profile = await self._crawler.fetch_seller_profile(seller_id=seller_id)
            expanded_candidates = await self._expand_profile_items(
                job=job,
                config=config,
                profile=profile,
                source_candidates=source_candidates,
                stage1_context=stage1_context,
                runtime_summary=runtime_summary,
            )

            seller_score = self._seller_scorer.score(
                seller_profile=profile,
                candidate_items=expanded_candidates,
                config=config,
            )
            if seller_score.accepted:
                accepted_candidate_ids = [candidate.id for candidate in expanded_candidates if candidate.id is not None]
                expanded_candidate_count = sum(
                    1 for candidate in expanded_candidates if candidate.source_type == DiscoveryCandidateSource.SELLER_EXPANSION
                )
                seed_source = max(
                    source_candidates,
                    key=lambda item: float(item.score_total or 0.0),
                )
                seller_record = DiscoveryCandidateSeller(
                    job_id=job.job_id,
                    group_name=job.group_name or job.job_name,
                    seller_id=seller_id,
                    seller_nickname=profile.seller_nickname or seed_source.seller_nickname,
                    seller_url=profile.seller_url,
                    source_item_id=seed_source.item_id,
                    candidate_item_count=seller_score.candidate_item_count,
                    virtual_item_count=seller_score.virtual_item_count,
                    feedback_count=seller_score.feedback_count,
                    average_candidate_score=seller_score.average_candidate_score,
                    score_total=seller_score.score_total,
                    score_breakdown=seller_score.score_breakdown,
                    summary=seller_score.summary,
                    theme_summary=seller_score.theme_summary,
                    raw_payload={
                        **seller_score.raw_payload,
                        "profile": profile.model_dump(mode="json"),
                        "source_candidate_ids": [candidate.id for candidate in source_candidates if candidate.id is not None],
                        "accepted_candidate_ids": accepted_candidate_ids,
                        "seller_item_count_expanded": expanded_candidate_count,
                    },
                )
                self._store.save_seller(seller_record)
                seller_count += 1

            job = job.model_copy(update={"seller_count": seller_count, "runtime_summary": runtime_summary, "updated_at": utc_now()})
            await on_job_updated(job)

            if runtime_state.stop_requested:
                return job
            if runtime_state.pause_requested:
                return job

        return job.model_copy(update={"runtime_summary": runtime_summary})

    async def _expand_profile_items(
        self,
        *,
        job: DiscoveryJob,
        config: DiscoveryConfig,
        profile: DiscoverySellerProfile,
        source_candidates: list[DiscoveryCandidateItem],
        stage1_context: DiscoveryStage1Context,
        runtime_summary: dict[str, Any],
    ) -> list[DiscoveryCandidateItem]:
        accepted: dict[str, DiscoveryCandidateItem] = {}
        for source in source_candidates:
            key = source.item_id or f"seed:{source.id}"
            accepted[key] = source

        for index, seller_item in enumerate(profile.items[: config.limits.max_seller_items_to_scan], start=1):
            if not str(seller_item.title or "").strip():
                continue
            increment_runtime_counter(runtime_summary, "seller_items_seen")
            item_key = seller_item.item_id or f"seller-item:{index}:{seller_item.title}"
            if item_key in accepted:
                continue

            search_item = _seller_item_to_search_item(
                seller_item,
                source_keyword=source_candidates[0].source_keyword or source_candidates[0].title,
                seller_nickname=profile.seller_nickname,
                page_index=index,
            )
            stage1_result = self._classifier.evaluate(search_item, stage1_context)
            if stage1_result.decision == "reject":
                increment_runtime_counter(runtime_summary, "seller_stage1_reject_count")
                record_reject_reason(runtime_summary, "seller_stage1", stage1_result.reject_reason)
                continue

            try:
                increment_runtime_counter(runtime_summary, "seller_detail_fetch_attempt_count")
                detail = await self._crawler.fetch_item_detail(search_item)
                increment_runtime_counter(runtime_summary, "seller_detail_fetch_success_count")
            except Exception as exc:
                increment_runtime_counter(runtime_summary, "seller_detail_fetch_fail_count")
                record_reject_reason(runtime_summary, "seller_detail_fetch", str(exc) or "detail fetch failed")
                continue
            detail = detail.model_copy(
                update={
                    "description": detail.description or profile.introduction,
                    "seller_id": detail.seller_id or profile.seller_id,
                    "seller_nickname": detail.seller_nickname or profile.seller_nickname,
                    "seller_feedback_count": (
                        profile.feedback_count
                        if detail.seller_feedback_count is None
                        else detail.seller_feedback_count
                    ),
                }
            )
            ai_result = await self._ai_bridge.evaluate_item(
                search_item=search_item,
                item_detail=detail,
                stage1_result=stage1_result,
            )
            ai_reject_reason = None
            if ai_result.hard_filter_reason:
                ai_reject_reason = ai_result.hard_filter_reason
            elif not ai_result.is_virtual:
                ai_reject_reason = "non-virtual item"
            elif not ai_result.is_copyable:
                ai_reject_reason = "non-copyable item"
            if ai_reject_reason is not None:
                increment_runtime_counter(runtime_summary, "seller_ai_reject_count")
                record_reject_reason(runtime_summary, "seller_ai", ai_reject_reason)
            score_result = self._item_scorer.score(
                search_item=search_item,
                item_detail=detail,
                stage1_result=stage1_result,
                ai_result=ai_result,
                config=config,
            )
            if not score_result.accepted:
                if ai_reject_reason is None:
                    increment_runtime_counter(runtime_summary, "seller_score_reject_count")
                    record_reject_reason(runtime_summary, "seller_score", score_result.hard_filter_reason or score_result.rejected_reason)
                continue

            candidate = DiscoveryCandidateItem(
                job_id=job.job_id,
                group_name=job.group_name or job.job_name,
                source_type=DiscoveryCandidateSource.SELLER_EXPANSION,
                source_keyword=source_candidates[0].source_keyword,
                source_seller_id=profile.seller_id,
                item_id=seller_item.item_id,
                seller_id=profile.seller_id,
                seller_nickname=profile.seller_nickname,
                title=seller_item.title,
                description=detail.description,
                price=seller_item.price,
                price_text=seller_item.price_text,
                wants_count=detail.wants_count,
                view_count=detail.view_count,
                seller_feedback_count=detail.seller_feedback_count,
                image_url=seller_item.image_url,
                item_url=seller_item.item_url,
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
                    "seller_profile": profile.model_dump(mode="json"),
                    "seller_item": seller_item.model_dump(mode="json"),
                },
            )
            saved = self._store.save_candidate(candidate)
            accepted[item_key] = saved
            increment_runtime_counter(runtime_summary, "seller_accepted_count")

        return list(accepted.values())
