"""Discovery extension package."""
from __future__ import annotations

from typing import TYPE_CHECKING, Any

from fastapi import APIRouter, HTTPException, Query
from fastapi.responses import PlainTextResponse
from pydantic import BaseModel

from extensions.discovery.config import DiscoveryConfig, load_discovery_config, save_discovery_config
from extensions.discovery.keyword_extractor import DiscoveryKeywordExtractor
from extensions.discovery.models import (
    DiscoveryBlacklistKeyword,
    DiscoveryBlacklistSearchBehavior,
    DiscoveryBlacklistScoreBehavior,
    DiscoveryCandidateItem,
    DiscoveryCandidateSeller,
    DiscoveryJob,
    DiscoveryPendingKeyword,
    DiscoverySeedKeyword,
    utc_now,
)

if TYPE_CHECKING:
    from extensions.discovery.job_service import DiscoveryJobService
    from extensions.discovery.store import DiscoveryStore

router = APIRouter()
prefix = "/api/ext/discovery"
tags = ["discovery"]
_JOB_SERVICE_INSTANCE: DiscoveryJobService | None = None


class DiscoveryKeywordCreateRequest(BaseModel):
    keyword: str
    group_name: str
    enabled: bool = True
    notes: str | None = None


class DiscoveryKeywordUpdateRequest(BaseModel):
    keyword: str | None = None
    group_name: str | None = None
    enabled: bool | None = None
    notes: str | None = None


class DiscoverySeedKeywordCreateRequest(DiscoveryKeywordCreateRequest):
    pass


class DiscoverySeedKeywordUpdateRequest(DiscoveryKeywordUpdateRequest):
    pass


class DiscoveryBlacklistKeywordCreateRequest(DiscoveryKeywordCreateRequest):
    search_behavior: DiscoveryBlacklistSearchBehavior = DiscoveryBlacklistSearchBehavior.EXCLUDE
    score_behavior: DiscoveryBlacklistScoreBehavior = DiscoveryBlacklistScoreBehavior.REJECT


class DiscoveryBlacklistKeywordUpdateRequest(DiscoveryKeywordUpdateRequest):
    search_behavior: DiscoveryBlacklistSearchBehavior | None = None
    score_behavior: DiscoveryBlacklistScoreBehavior | None = None


class DiscoveryKeywordImportRequest(BaseModel):
    text: str
    group_name: str
    enabled: bool = True
    notes: str | None = None
    source_ref: str | None = None


class DiscoveryBlacklistKeywordImportRequest(DiscoveryKeywordImportRequest):
    search_behavior: DiscoveryBlacklistSearchBehavior = DiscoveryBlacklistSearchBehavior.EXCLUDE
    score_behavior: DiscoveryBlacklistScoreBehavior = DiscoveryBlacklistScoreBehavior.REJECT


class DiscoveryGroupDeleteResponse(BaseModel):
    deleted_count: int


class DiscoveryImportResponse(BaseModel):
    created_count: int
    ignored_existing_count: int
    ignored_empty_count: int
    ignored_duplicate_count: int
    records: list[dict]


class DiscoveryJobCreateRequest(BaseModel):
    name: str | None = None
    config_overrides: dict[str, Any] | None = None


class DiscoveryCandidateUpdateRequest(BaseModel):
    group_name: str | None = None
    summary: str | None = None


class DiscoverySellerUpdateRequest(BaseModel):
    group_name: str | None = None


class DiscoveryPendingKeywordUpdateRequest(BaseModel):
    keyword: str | None = None
    group_name: str | None = None
    enabled: bool | None = None
    notes: str | None = None


class DiscoveryPendingKeywordImportToSeedsRequest(BaseModel):
    ids: list[int]
    target_group: str | None = None


def _store() -> DiscoveryStore:
    from extensions.discovery.store import DiscoveryStore

    return DiscoveryStore()


def _job_service() -> DiscoveryJobService:
    from extensions.discovery.job_service import DiscoveryJobService

    global _JOB_SERVICE_INSTANCE
    if _JOB_SERVICE_INSTANCE is None:
        _JOB_SERVICE_INSTANCE = DiscoveryJobService(store=_store())
    return _JOB_SERVICE_INSTANCE


def _normalize_group_name(value: str) -> str:
    text = " ".join(str(value or "").strip().split())
    if not text:
        raise HTTPException(status_code=400, detail="group_name cannot be empty.")
    return text


def _normalize_keyword(value: str) -> str:
    text = " ".join(str(value or "").strip().split())
    if not text:
        raise HTTPException(status_code=400, detail="keyword cannot be empty.")
    return text


def _parse_enabled(value: str | None) -> bool | None:
    if value is None or value == "":
        return None
    lowered = value.lower()
    if lowered in {"1", "true", "yes", "on"}:
        return True
    if lowered in {"0", "false", "no", "off"}:
        return False
    raise HTTPException(status_code=400, detail="enabled filter must be boolean.")


def _seed_to_response(record: DiscoverySeedKeyword) -> dict:
    return record.model_dump(mode="json")


def _blacklist_to_response(record: DiscoveryBlacklistKeyword) -> dict:
    return record.model_dump(mode="json")


def _job_to_response(job: DiscoveryJob) -> dict:
    return job.model_dump(mode="json")


def _candidate_to_response(candidate: DiscoveryCandidateItem) -> dict:
    return candidate.model_dump(mode="json")


def _seller_to_response(seller: DiscoveryCandidateSeller) -> dict:
    return seller.model_dump(mode="json")


def _pending_keyword_to_response(record: DiscoveryPendingKeyword) -> dict:
    return record.model_dump(mode="json")


def _build_keyword_create_kwargs(payload: DiscoveryKeywordCreateRequest) -> dict:
    return {
        "keyword": _normalize_keyword(payload.keyword),
        "group_name": _normalize_group_name(payload.group_name),
        "enabled": payload.enabled,
        "notes": payload.notes,
    }


def _build_keyword_update_kwargs(existing, payload: DiscoveryKeywordUpdateRequest) -> dict:
    return {
        "keyword": _normalize_keyword(payload.keyword) if payload.keyword is not None else existing.keyword,
        "group_name": _normalize_group_name(payload.group_name) if payload.group_name is not None else existing.group_name,
        "enabled": payload.enabled if payload.enabled is not None else existing.enabled,
        "notes": payload.notes if payload.notes is not None else existing.notes,
    }


def _translate_value_error(exc: ValueError) -> HTTPException:
    message = str(exc)
    status_code = 404 if "not found" in message else 400
    return HTTPException(status_code=status_code, detail=message)


def _get_candidate_or_404(record_id: int) -> DiscoveryCandidateItem:
    candidate = _store().get_candidate(record_id)
    if candidate is None:
        raise HTTPException(status_code=404, detail="candidate not found")
    return candidate


def _get_seller_or_404(record_id: int) -> DiscoveryCandidateSeller:
    seller = _store().get_seller(record_id)
    if seller is None:
        raise HTTPException(status_code=404, detail="seller not found")
    return seller


def _get_pending_keyword_or_404(record_id: int) -> DiscoveryPendingKeyword:
    record = _store().get_pending_keyword(record_id)
    if record is None:
        raise HTTPException(status_code=404, detail="pending keyword not found")
    return record


def _build_candidate_extract_context(candidate: DiscoveryCandidateItem) -> tuple[str, str]:
    return candidate.title, candidate.description or ""


def _build_seller_extract_context(store: DiscoveryStore, seller: DiscoveryCandidateSeller) -> tuple[str, str]:
    candidate_context_parts: list[str] = []
    related_candidates = store.list_candidates(job_id=seller.job_id, seller_id=seller.seller_id)
    for item in related_candidates[:10]:
        combined = " - ".join(
            part.strip()
            for part in [item.title or "", item.description or ""]
            if str(part or "").strip()
        )
        if combined:
            candidate_context_parts.append(combined)

    raw_payload = seller.raw_payload or {}
    theme_summary = seller.theme_summary or ""
    summary = seller.summary or ""
    profile = raw_payload.get("profile") if isinstance(raw_payload, dict) else None
    intro = ""
    if isinstance(profile, dict):
        intro = str(profile.get("introduction") or "").strip()

    title = seller.seller_nickname or seller.seller_id
    description = "\n".join(
        part for part in [theme_summary, summary, intro, "\n".join(candidate_context_parts)] if str(part or "").strip()
    )
    return title, description


def _extract_keywords_to_pending(
    *,
    store: DiscoveryStore,
    job_id: str | None,
    group_name: str,
    source_type: str,
    source_record_type: str,
    source_record_id: int,
    source_ref: str | None,
    title: str,
    description: str,
) -> dict[str, Any]:
    config = load_discovery_config()
    keywords = DiscoveryKeywordExtractor().extract(
        title=title,
        description=description,
        limit=config.limits.extracted_keywords_per_item,
    )
    created: list[DiscoveryPendingKeyword] = []
    ignored_existing = 0
    for keyword in keywords:
        record = DiscoveryPendingKeyword(
            job_id=job_id,
            keyword=keyword,
            group_name=group_name,
            enabled=True,
            source_type=source_type,
            source_ref=source_ref,
            source_record_type=source_record_type,
            source_record_id=source_record_id,
            context_text="\n".join(part for part in [title, description] if str(part or "").strip()),
            updated_at=utc_now(),
        )
        try:
            created.append(store.save_pending_keyword(record))
        except Exception as exc:
            detail = str(exc).lower()
            if "unique" in detail or "constraint" in detail:
                ignored_existing += 1
                continue
            raise
    return {
        "created_count": len(created),
        "ignored_existing_count": ignored_existing,
        "ignored_empty_count": 0,
        "ignored_duplicate_count": max(len(keywords) - len(set(keywords)), 0),
        "records": [_pending_keyword_to_response(record) for record in created],
    }


@router.get("/config", response_model=dict)
async def get_discovery_config():
    return load_discovery_config().model_dump(mode="json")


@router.put("/config", response_model=dict)
async def update_discovery_config(payload: dict):
    config = DiscoveryConfig(**payload)
    save_discovery_config(config)
    return config.model_dump(mode="json")


@router.get("/seed-keywords")
async def list_seed_keywords(group_name: str | None = Query(default=None), enabled: str | None = Query(default=None)):
    store = _store()
    return [
        _seed_to_response(record)
        for record in store.list_seed_keywords(group_name=group_name, enabled=_parse_enabled(enabled))
    ]


@router.get("/seed-keywords/groups")
async def list_seed_keyword_groups():
    return {"groups": _store().list_seed_keyword_groups()}


@router.post("/seed-keywords")
async def create_seed_keyword(payload: DiscoverySeedKeywordCreateRequest):
    created = _store().save_seed_keyword(DiscoverySeedKeyword(**_build_keyword_create_kwargs(payload)))
    return _seed_to_response(created)


@router.patch("/seed-keywords/{record_id}")
async def update_seed_keyword(record_id: int, payload: DiscoverySeedKeywordUpdateRequest):
    store = _store()
    existing = store.get_seed_keyword(record_id)
    if existing is None:
        raise HTTPException(status_code=404, detail="seed keyword not found")
    updated = existing.model_copy(update=_build_keyword_update_kwargs(existing, payload))
    return _seed_to_response(store.save_seed_keyword(updated))


@router.delete("/seed-keywords/{record_id}")
async def delete_seed_keyword(record_id: int):
    if not _store().delete_seed_keyword(record_id):
        raise HTTPException(status_code=404, detail="seed keyword not found")
    return {"message": "deleted"}


@router.delete("/seed-keywords/groups/{group_name:path}")
async def delete_seed_keyword_group(group_name: str):
    deleted_count = _store().delete_seed_keyword_group(_normalize_group_name(group_name))
    return DiscoveryGroupDeleteResponse(deleted_count=deleted_count).model_dump(mode="json")


@router.post("/seed-keywords/import")
async def import_seed_keywords(payload: DiscoveryKeywordImportRequest):
    result = _store().import_seed_keywords(
        text=payload.text,
        group_name=_normalize_group_name(payload.group_name),
        enabled=payload.enabled,
        notes=payload.notes,
        source_ref=payload.source_ref,
    )
    result["records"] = [_seed_to_response(record) for record in result["records"]]
    return DiscoveryImportResponse(**result).model_dump(mode="json")


@router.get("/seed-keywords/export")
async def export_seed_keywords(group_name: str | None = Query(default=None), enabled: str | None = Query(default=None)):
    text = _store().export_seed_keywords(group_name=group_name, enabled=_parse_enabled(enabled))
    return PlainTextResponse(text, media_type="text/plain; charset=utf-8")


@router.get("/blacklist-keywords")
async def list_blacklist_keywords(group_name: str | None = Query(default=None), enabled: str | None = Query(default=None)):
    store = _store()
    return [
        _blacklist_to_response(record)
        for record in store.list_blacklist_keywords(group_name=group_name, enabled=_parse_enabled(enabled))
    ]


@router.get("/blacklist-keywords/groups")
async def list_blacklist_keyword_groups():
    return {"groups": _store().list_blacklist_keyword_groups()}


@router.post("/blacklist-keywords")
async def create_blacklist_keyword(payload: DiscoveryBlacklistKeywordCreateRequest):
    created = _store().save_blacklist_keyword(
        DiscoveryBlacklistKeyword(
            **_build_keyword_create_kwargs(payload),
            search_behavior=payload.search_behavior,
            score_behavior=payload.score_behavior,
        )
    )
    return _blacklist_to_response(created)


@router.patch("/blacklist-keywords/{record_id}")
async def update_blacklist_keyword(record_id: int, payload: DiscoveryBlacklistKeywordUpdateRequest):
    store = _store()
    existing = store.get_blacklist_keyword(record_id)
    if existing is None:
        raise HTTPException(status_code=404, detail="blacklist keyword not found")
    updated = existing.model_copy(update=_build_keyword_update_kwargs(existing, payload))
    if payload.search_behavior is not None:
        updated.search_behavior = payload.search_behavior
    if payload.score_behavior is not None:
        updated.score_behavior = payload.score_behavior
    return _blacklist_to_response(store.save_blacklist_keyword(updated))


@router.delete("/blacklist-keywords/{record_id}")
async def delete_blacklist_keyword(record_id: int):
    if not _store().delete_blacklist_keyword(record_id):
        raise HTTPException(status_code=404, detail="blacklist keyword not found")
    return {"message": "deleted"}


@router.delete("/blacklist-keywords/groups/{group_name:path}")
async def delete_blacklist_keyword_group(group_name: str):
    deleted_count = _store().delete_blacklist_keyword_group(_normalize_group_name(group_name))
    return DiscoveryGroupDeleteResponse(deleted_count=deleted_count).model_dump(mode="json")


@router.post("/blacklist-keywords/import")
async def import_blacklist_keywords(payload: DiscoveryBlacklistKeywordImportRequest):
    result = _store().import_blacklist_keywords(
        text=payload.text,
        group_name=_normalize_group_name(payload.group_name),
        enabled=payload.enabled,
        notes=payload.notes,
        source_ref=payload.source_ref,
        search_behavior=payload.search_behavior,
        score_behavior=payload.score_behavior,
    )
    result["records"] = [_blacklist_to_response(record) for record in result["records"]]
    return DiscoveryImportResponse(**result).model_dump(mode="json")


@router.get("/blacklist-keywords/export")
async def export_blacklist_keywords(group_name: str | None = Query(default=None), enabled: str | None = Query(default=None)):
    text = _store().export_blacklist_keywords(group_name=group_name, enabled=_parse_enabled(enabled))
    return PlainTextResponse(text, media_type="text/plain; charset=utf-8")


@router.post("/jobs")
async def create_discovery_job(payload: DiscoveryJobCreateRequest):
    try:
        job = _job_service().create_job(name=payload.name, config_overrides=payload.config_overrides)
    except ValueError as exc:
        raise _translate_value_error(exc) from exc
    return _job_to_response(job)


@router.get("/jobs")
async def list_discovery_jobs():
    return [_job_to_response(job) for job in _job_service().list_jobs()]


@router.get("/jobs/{job_id}")
async def get_discovery_job(job_id: str):
    try:
        job = _job_service().get_job(job_id)
    except ValueError as exc:
        raise _translate_value_error(exc) from exc
    return _job_to_response(job)


@router.post("/jobs/{job_id}/start")
async def start_discovery_job(job_id: str):
    try:
        job = await _job_service().start_job(job_id)
    except ValueError as exc:
        raise _translate_value_error(exc) from exc
    return _job_to_response(job)


@router.post("/jobs/{job_id}/pause")
async def pause_discovery_job(job_id: str):
    try:
        job = await _job_service().pause_job(job_id)
    except ValueError as exc:
        raise _translate_value_error(exc) from exc
    return _job_to_response(job)


@router.post("/jobs/{job_id}/resume")
async def resume_discovery_job(job_id: str):
    try:
        job = await _job_service().resume_job(job_id)
    except ValueError as exc:
        raise _translate_value_error(exc) from exc
    return _job_to_response(job)


@router.post("/jobs/{job_id}/stop")
async def stop_discovery_job(job_id: str):
    try:
        job = await _job_service().stop_job(job_id)
    except ValueError as exc:
        raise _translate_value_error(exc) from exc
    return _job_to_response(job)


@router.delete("/jobs/{job_id}")
async def delete_discovery_job(job_id: str):
    try:
        await _job_service().delete_job(job_id)
    except ValueError as exc:
        raise _translate_value_error(exc) from exc
    return {"message": "deleted"}


@router.get("/jobs/{job_id}/candidates")
async def list_discovery_job_candidates(
    job_id: str,
    group_name: str | None = Query(default=None),
    sort_by: str | None = Query(default=None),
    sort_order: str | None = Query(default=None),
):
    try:
        _job_service().get_job(job_id)
        candidates = _store().list_candidates(
            job_id=job_id,
            group_name=group_name,
            sort_by=sort_by,
            sort_order=sort_order,
        )
    except ValueError as exc:
        raise _translate_value_error(exc) from exc
    return [_candidate_to_response(candidate) for candidate in candidates]


@router.get("/jobs/{job_id}/candidate-groups")
async def list_discovery_job_candidate_groups(job_id: str):
    try:
        _job_service().get_job(job_id)
    except ValueError as exc:
        raise _translate_value_error(exc) from exc
    return {"groups": _store().list_candidate_groups(job_id=job_id)}


@router.delete("/jobs/{job_id}/candidate-groups/{group_name:path}")
async def delete_discovery_job_candidate_group(job_id: str, group_name: str):
    try:
        _job_service().get_job(job_id)
    except ValueError as exc:
        raise _translate_value_error(exc) from exc
    deleted_count = _store().delete_candidate_group(job_id=job_id, group_name=_normalize_group_name(group_name))
    return DiscoveryGroupDeleteResponse(deleted_count=deleted_count).model_dump(mode="json")


@router.get("/jobs/{job_id}/sellers")
async def list_discovery_job_sellers(
    job_id: str,
    group_name: str | None = Query(default=None),
    sort_by: str | None = Query(default=None),
    sort_order: str | None = Query(default=None),
):
    try:
        _job_service().get_job(job_id)
        sellers = _store().list_sellers(
            job_id=job_id,
            group_name=group_name,
            sort_by=sort_by,
            sort_order=sort_order,
        )
    except ValueError as exc:
        raise _translate_value_error(exc) from exc
    return [_seller_to_response(seller) for seller in sellers]


@router.get("/jobs/{job_id}/seller-groups")
async def list_discovery_job_seller_groups(job_id: str):
    try:
        _job_service().get_job(job_id)
    except ValueError as exc:
        raise _translate_value_error(exc) from exc
    return {"groups": _store().list_seller_groups(job_id=job_id)}


@router.delete("/jobs/{job_id}/seller-groups/{group_name:path}")
async def delete_discovery_job_seller_group(job_id: str, group_name: str):
    try:
        _job_service().get_job(job_id)
    except ValueError as exc:
        raise _translate_value_error(exc) from exc
    deleted_count = _store().delete_seller_group(job_id=job_id, group_name=_normalize_group_name(group_name))
    return DiscoveryGroupDeleteResponse(deleted_count=deleted_count).model_dump(mode="json")


@router.patch("/candidates/{record_id}")
async def update_discovery_candidate(record_id: int, payload: DiscoveryCandidateUpdateRequest):
    store = _store()
    candidate = _get_candidate_or_404(record_id)
    update_data: dict[str, Any] = {"updated_at": utc_now()}
    if payload.group_name is not None:
        update_data["group_name"] = _normalize_group_name(payload.group_name)
    if payload.summary is not None:
        update_data["summary"] = payload.summary
    updated = candidate.model_copy(update=update_data)
    return _candidate_to_response(store.save_candidate(updated))


@router.delete("/candidates/{record_id}")
async def delete_discovery_candidate(record_id: int):
    if not _store().delete_candidate(record_id):
        raise HTTPException(status_code=404, detail="candidate not found")
    return {"message": "deleted"}


@router.post("/candidates/{record_id}/extract-keywords")
async def extract_discovery_candidate_keywords(record_id: int):
    store = _store()
    candidate = _get_candidate_or_404(record_id)
    title, description = _build_candidate_extract_context(candidate)
    result = _extract_keywords_to_pending(
        store=store,
        job_id=candidate.job_id,
        group_name=load_discovery_config().groups.pending_keyword_group_name,
        source_type="item",
        source_record_type="candidate_item",
        source_record_id=candidate.id or record_id,
        source_ref=candidate.item_id or candidate.item_url,
        title=title,
        description=description,
    )
    return DiscoveryImportResponse(**result).model_dump(mode="json")


@router.patch("/sellers/{record_id}")
async def update_discovery_seller(record_id: int, payload: DiscoverySellerUpdateRequest):
    store = _store()
    seller = _get_seller_or_404(record_id)
    update_data: dict[str, Any] = {"updated_at": utc_now()}
    if payload.group_name is not None:
        update_data["group_name"] = _normalize_group_name(payload.group_name)
    updated = seller.model_copy(update=update_data)
    return _seller_to_response(store.save_seller(updated))


@router.delete("/sellers/{record_id}")
async def delete_discovery_seller(record_id: int):
    if not _store().delete_seller(record_id):
        raise HTTPException(status_code=404, detail="seller not found")
    return {"message": "deleted"}


@router.post("/sellers/{record_id}/extract-keywords")
async def extract_discovery_seller_keywords(record_id: int):
    store = _store()
    seller = _get_seller_or_404(record_id)
    title, description = _build_seller_extract_context(store, seller)
    result = _extract_keywords_to_pending(
        store=store,
        job_id=seller.job_id,
        group_name=load_discovery_config().groups.pending_keyword_group_name,
        source_type="seller",
        source_record_type="candidate_seller",
        source_record_id=seller.id or record_id,
        source_ref=seller.seller_id,
        title=title,
        description=description,
    )
    return DiscoveryImportResponse(**result).model_dump(mode="json")


@router.get("/pending-keywords")
async def list_discovery_pending_keywords(job_id: str | None = Query(default=None), group_name: str | None = Query(default=None)):
    return [
        _pending_keyword_to_response(record)
        for record in _store().list_pending_keywords(job_id=job_id, group_name=group_name)
    ]


@router.get("/pending-keywords/groups")
async def list_discovery_pending_keyword_groups(job_id: str | None = Query(default=None)):
    return {"groups": _store().list_pending_keyword_groups(job_id=job_id)}


@router.patch("/pending-keywords/{record_id}")
async def update_discovery_pending_keyword(record_id: int, payload: DiscoveryPendingKeywordUpdateRequest):
    store = _store()
    record = _get_pending_keyword_or_404(record_id)
    update_data: dict[str, Any] = {"updated_at": utc_now()}
    if payload.keyword is not None:
        update_data["keyword"] = _normalize_keyword(payload.keyword)
    if payload.group_name is not None:
        update_data["group_name"] = _normalize_group_name(payload.group_name)
    if payload.enabled is not None:
        update_data["enabled"] = payload.enabled
    if payload.notes is not None:
        update_data["notes"] = payload.notes
    updated = record.model_copy(update=update_data)
    return _pending_keyword_to_response(store.save_pending_keyword(updated))


@router.delete("/pending-keywords/{record_id}")
async def delete_discovery_pending_keyword(record_id: int):
    if not _store().delete_pending_keyword(record_id):
        raise HTTPException(status_code=404, detail="pending keyword not found")
    return {"message": "deleted"}


@router.delete("/pending-keywords/groups/{group_name:path}")
async def delete_discovery_pending_keyword_group(group_name: str, job_id: str | None = Query(default=None)):
    deleted_count = _store().delete_pending_keyword_group(
        job_id=job_id,
        group_name=_normalize_group_name(group_name),
    )
    return DiscoveryGroupDeleteResponse(deleted_count=deleted_count).model_dump(mode="json")


@router.post("/pending-keywords/import-to-seeds")
async def import_pending_keywords_to_seeds(payload: DiscoveryPendingKeywordImportToSeedsRequest):
    ids = [int(record_id) for record_id in payload.ids if int(record_id) > 0]
    if not ids:
        raise HTTPException(status_code=400, detail="ids cannot be empty")
    result = _store().import_pending_keywords_to_seeds(
        record_ids=ids,
        target_group=_normalize_group_name(payload.target_group) if payload.target_group else None,
    )
    return {
        "imported_count": result["imported_count"],
        "skipped_count": result["skipped_count"],
        "errors": result["errors"],
    }
