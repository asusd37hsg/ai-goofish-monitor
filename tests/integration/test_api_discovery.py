import os
import shutil
from pathlib import Path
from datetime import datetime, timedelta

from fastapi import FastAPI
from fastapi.testclient import TestClient

from extensions.discovery import router as discovery_router


def build_discovery_client() -> TestClient:
    original_cwd = Path.cwd()
    base_dir = (original_cwd / "state/test-discovery-api").resolve()
    base_dir.mkdir(parents=True, exist_ok=True)
    workspace = base_dir / "current"
    if workspace.exists():
        shutil.rmtree(workspace, ignore_errors=True)
    workspace.mkdir(parents=True, exist_ok=True)
    os.environ["APP_DATABASE_FILE"] = str((workspace / "app.sqlite3").resolve())
    os.chdir(workspace)
    app = FastAPI()
    app.include_router(discovery_router, prefix="/api/ext/discovery", tags=["discovery"])
    client = TestClient(app)
    client._discovery_workspace = workspace
    client._original_cwd = original_cwd
    return client


def cleanup_discovery_client(client: TestClient) -> None:
    import extensions.discovery as discovery_module

    discovery_module._JOB_SERVICE_INSTANCE = None
    original_cwd = getattr(client, "_original_cwd", None)
    if original_cwd is not None:
        os.chdir(original_cwd)
    workspace = getattr(client, "_discovery_workspace", None)
    if workspace is not None:
        shutil.rmtree(workspace, ignore_errors=True)
        expected_db = str((Path(workspace) / "app.sqlite3").resolve())
        if os.environ.get("APP_DATABASE_FILE") == expected_db:
            os.environ.pop("APP_DATABASE_FILE", None)


def test_seed_keyword_crud_and_group_clear():
    client = build_discovery_client()
    try:
        create_response = client.post(
            "/api/ext/discovery/seed-keywords",
            json={
                "keyword": "影视软件",
                "group_name": "默认种子",
                "enabled": True,
                "notes": "首批种子",
            },
        )
        assert create_response.status_code == 200
        created = create_response.json()
        assert created["keyword"] == "影视软件"
        assert created["group_name"] == "默认种子"

        list_response = client.get("/api/ext/discovery/seed-keywords")
        assert list_response.status_code == 200
        assert len(list_response.json()) == 1

        update_response = client.patch(
            f"/api/ext/discovery/seed-keywords/{created['id']}",
            json={"keyword": "影视 软件包", "enabled": False},
        )
        assert update_response.status_code == 200
        updated = update_response.json()
        assert updated["keyword"] == "影视 软件包"
        assert updated["enabled"] is False
        assert updated["normalized_keyword"] == "影视 软件包"

        groups_response = client.get("/api/ext/discovery/seed-keywords/groups")
        assert groups_response.status_code == 200
        assert groups_response.json()["groups"] == ["默认种子"]

        clear_response = client.delete("/api/ext/discovery/seed-keywords/groups/%E9%BB%98%E8%AE%A4%E7%A7%8D%E5%AD%90")
        assert clear_response.status_code == 200
        assert clear_response.json()["deleted_count"] == 1

        final_list_response = client.get("/api/ext/discovery/seed-keywords")
        assert final_list_response.status_code == 200
        assert final_list_response.json() == []
    finally:
        cleanup_discovery_client(client)


def test_seed_keyword_import_export_and_filter():
    client = build_discovery_client()
    try:
        import_response = client.post(
            "/api/ext/discovery/seed-keywords/import",
            json={
                "text": "影视软件\n\n影视软件\n资料包\n",
                "group_name": "默认种子",
                "enabled": True,
            },
        )
        assert import_response.status_code == 200
        result = import_response.json()
        assert result["created_count"] == 2
        assert result["ignored_empty_count"] == 1
        assert result["ignored_duplicate_count"] == 1

        disabled_create = client.post(
            "/api/ext/discovery/seed-keywords",
            json={"keyword": "教程合集", "group_name": "默认种子", "enabled": False},
        )
        assert disabled_create.status_code == 200

        enabled_only = client.get("/api/ext/discovery/seed-keywords", params={"enabled": "true"})
        assert enabled_only.status_code == 200
        assert len(enabled_only.json()) == 2

        export_response = client.get("/api/ext/discovery/seed-keywords/export", params={"group_name": "默认种子"})
        assert export_response.status_code == 200
        assert export_response.text.splitlines() == ["影视软件", "资料包", "教程合集"]
    finally:
        cleanup_discovery_client(client)


def test_blacklist_keyword_crud_import_and_export():
    client = build_discovery_client()
    try:
        empty_response = client.get("/api/ext/discovery/blacklist-keywords")
        assert empty_response.status_code == 200
        assert empty_response.json() == []

        create_response = client.post(
            "/api/ext/discovery/blacklist-keywords",
            json={
                "keyword": "激活码",
                "group_name": "默认排除词",
                "enabled": True,
                "notes": "淘汰",
            },
        )
        assert create_response.status_code == 200
        created = create_response.json()
        assert created["keyword"] == "激活码"
        assert created["notes"] == "淘汰"

        update_response = client.patch(
            f"/api/ext/discovery/blacklist-keywords/{created['id']}",
            json={"notes": "人工确认淘汰"},
        )
        assert update_response.status_code == 200
        updated = update_response.json()
        assert updated["notes"] == "人工确认淘汰"

        import_response = client.post(
            "/api/ext/discovery/blacklist-keywords/import",
            json={
                "text": "一机一码\n\n激活码\n激活码\n",
                "group_name": "默认排除词",
                "enabled": True,
            },
        )
        assert import_response.status_code == 200
        imported = import_response.json()
        assert imported["created_count"] == 1
        assert imported["ignored_existing_count"] == 1
        assert imported["ignored_empty_count"] == 1
        assert imported["ignored_duplicate_count"] == 1

        export_response = client.get("/api/ext/discovery/blacklist-keywords/export")
        assert export_response.status_code == 200
        assert export_response.text.splitlines() == ["激活码", "一机一码"]

        delete_response = client.delete(f"/api/ext/discovery/blacklist-keywords/{created['id']}")
        assert delete_response.status_code == 200
    finally:
        cleanup_discovery_client(client)


def test_discovery_config_api_round_trip_supports_new_sections_and_defaults():
    client = build_discovery_client()
    try:
        initial = client.get("/api/ext/discovery/config")
        assert initial.status_code == 200
        initial_payload = initial.json()
        assert initial_payload["thresholds"]["candidate_item_score_min"] == 75
        assert initial_payload["thresholds"]["candidate_seller_score_min"] == 80
        assert initial_payload["thresholds"]["seller_mining_source_score_min"] == 90
        assert initial_payload["score_mode"] == "percent"
        assert initial_payload["weights"]["item"]["wants"] == 32
        assert initial_payload["levels"]["item"]["copyable"]["partial"] == 50
        assert initial_payload["bands"]["seller"]["feedback_count"][-1]["score"] == 100
        assert initial_payload["crawler"]["warmup_homepage"] is True
        assert initial_payload["rotation"]["account_enabled"] is False
        assert initial_payload["ai"]["max_retries"] == 3
        assert initial_payload["ai"]["max_consecutive_failures"] == 8
        assert initial_payload["ai"]["min_attempts_for_failure_rate"] == 10

        update_response = client.put(
            "/api/ext/discovery/config",
            json={
                "enabled": True,
                "thresholds": {
                    "candidate_item_score_min": 78,
                    "candidate_seller_score_min": 82,
                    "seller_mining_source_score_min": 93,
                    "min_price": 3,
                    "min_wants": 35,
                    "min_views": 1500,
                    "min_seller_feedback_count": 4,
                },
                "weights": {
                    "item": {
                        "wants": 32,
                        "virtual": 18,
                        "copyable": 18,
                        "demand": 14,
                        "price": 18,
                    },
                    "seller": {
                        "candidate_count": 38,
                        "average_score": 32,
                        "virtual_inventory": 20,
                        "feedback_count": 10,
                    },
                },
                "levels": {
                    "item": {
                        "virtual": {"clear": 100, "probable": 60, "no": 0},
                        "copyable": {"full": 100, "partial": 50, "no": 0},
                    }
                },
                "bands": {
                    "item": {
                        "wants": [
                            {"min": 30, "max": 59, "score": 37.5},
                            {"min": 60, "score": 100},
                        ],
                        "views": [
                            {"min": 1500, "max": 9999, "score": 64.29},
                            {"min": 10000, "score": 100},
                        ],
                        "price": [
                            {"min": 2.01, "max": 9.99, "score": 22.22},
                            {"min": 10, "max": 30, "score": 100},
                            {"min": 30.01, "score": 61.11},
                        ],
                    },
                    "seller": {
                        "candidate_count": [
                            {"min": 1, "max": 1, "score": 30},
                            {"min": 2, "score": 100},
                        ],
                        "average_score": [
                            {"min": 80, "max": 89.99, "score": 62.5},
                            {"min": 90, "score": 100},
                        ],
                        "virtual_inventory_share": [
                            {"min": 50, "max": 69.99, "score": 60},
                            {"min": 70, "score": 100},
                        ],
                        "feedback_count": [
                            {"min": 4, "max": 19, "score": 60},
                            {"min": 20, "score": 100},
                        ],
                    },
                },
                "limits": {
                    "pages_per_seed": 2,
                    "max_candidates_per_seed": 10,
                    "max_seller_items_to_scan": 30,
                    "extracted_keywords_per_item": 4,
                },
                "groups": {
                    "seed_keyword_group_name": "默认种子",
                    "blacklist_keyword_group_name": "默认排除词",
                    "pending_keyword_group_name": "待审核关键词",
                    "job_group_name_prefix": "discovery",
                },
                "ai": {
                    "max_retries": 4,
                    "retry_backoff_ms": 300,
                    "max_consecutive_failures": 10,
                    "min_attempts_for_failure_rate": 12,
                    "max_failure_rate_percent": 40,
                    "allow_summary_repair": True,
                    "warning_error_message_max_items": 6,
                },
            },
        )
        assert update_response.status_code == 200
        updated_payload = update_response.json()
        assert updated_payload["score_mode"] == "percent"
        assert updated_payload["thresholds"]["seller_mining_source_score_min"] == 93
        assert updated_payload["weights"]["item"]["wants"] == 32
        assert updated_payload["levels"]["item"]["copyable"]["partial"] == 50
        assert updated_payload["bands"]["item"]["wants"][0]["score"] == 37.5
        assert "feedback_count" not in updated_payload["bands"]["item"]

        fetched = client.get("/api/ext/discovery/config")
        assert fetched.status_code == 200
        fetched_payload = fetched.json()
        assert fetched_payload["score_mode"] == "percent"
        assert fetched_payload["thresholds"]["candidate_item_score_min"] == 78
        assert fetched_payload["thresholds"]["candidate_seller_score_min"] == 82
        assert fetched_payload["thresholds"]["seller_mining_source_score_min"] == 93
        assert fetched_payload["weights"]["seller"]["average_score"] == 32
        assert "seller_specialization" not in fetched_payload["weights"]["item"]
        assert "seller_specialization" not in fetched_payload["levels"]["item"]
        assert fetched_payload["bands"]["seller"]["candidate_count"][1]["score"] == 100
        assert fetched_payload["crawler"]["warmup_homepage"] is True
        assert fetched_payload["rotation"]["proxy_enabled"] is False
        assert fetched_payload["ai"]["max_retries"] == 4
        assert fetched_payload["ai"]["min_attempts_for_failure_rate"] == 12
        assert fetched_payload["ai"]["max_failure_rate_percent"] == 40
    finally:
        cleanup_discovery_client(client)


def test_discovery_config_api_put_partial_payload_backfills_new_sections_defaults():
    client = build_discovery_client()
    try:
        response = client.put(
            "/api/ext/discovery/config",
            json={
                "enabled": True,
                "thresholds": {
                    "candidate_item_score_min": 76,
                    "candidate_seller_score_min": 81,
                },
            },
        )
        assert response.status_code == 200
        payload = response.json()
        assert payload["thresholds"]["candidate_item_score_min"] == 76
        assert payload["thresholds"]["candidate_seller_score_min"] == 81
        assert payload["thresholds"]["seller_mining_source_score_min"] == 90
        assert payload["score_mode"] == "percent"
        assert payload["weights"]["item"]["wants"] == 32
        assert payload["levels"]["item"]["virtual"]["clear"] == 100
        assert "feedback_count" not in payload["bands"]["item"]
        assert payload["bands"]["seller"]["feedback_count"][-1]["score"] == 100
        assert payload["crawler"]["anti_detection_enabled"] is True
        assert payload["ai"]["max_retries"] == 3
        assert payload["ai"]["min_attempts_for_failure_rate"] == 10
        assert payload["ai"]["allow_summary_repair"] is True
    finally:
        cleanup_discovery_client(client)


def test_discovery_job_api_flow():
    client = build_discovery_client()
    try:
        seed_response = client.post(
            "/api/ext/discovery/seed-keywords",
            json={"keyword": "外贸邮箱软件", "group_name": "默认种子", "enabled": True},
        )
        assert seed_response.status_code == 200

        create_job = client.post(
            "/api/ext/discovery/jobs",
            json={"name": "job-api", "config_overrides": {"limits": {"pages_per_seed": 1, "max_candidates_per_seed": 5}}},
        )
        assert create_job.status_code == 200
        job = create_job.json()
        assert job["job_name"] == "job-api"
        assert "runtime_summary" in job
        assert job["runtime_summary"]["search_items_seen"] == 0
        assert job["config_overrides_snapshot"] == {"limits": {"pages_per_seed": 1, "max_candidates_per_seed": 5}}

        jobs = client.get("/api/ext/discovery/jobs")
        assert jobs.status_code == 200
        assert len(jobs.json()) == 1
        assert "runtime_summary" in jobs.json()[0]
        assert jobs.json()[0]["config_overrides_snapshot"] == {"limits": {"pages_per_seed": 1, "max_candidates_per_seed": 5}}

        candidates = client.get(f"/api/ext/discovery/jobs/{job['job_id']}/candidates")
        assert candidates.status_code == 200
        assert candidates.json() == []

        sellers = client.get(f"/api/ext/discovery/jobs/{job['job_id']}/sellers")
        assert sellers.status_code == 200
        assert sellers.json() == []
    finally:
        cleanup_discovery_client(client)


def test_discovery_sorting_supports_candidates_and_sellers():
    client = build_discovery_client()
    try:
        seed_response = client.post(
            "/api/ext/discovery/seed-keywords",
            json={"keyword": "test", "group_name": "group", "enabled": True},
        )
        assert seed_response.status_code == 200

        create_job = client.post("/api/ext/discovery/jobs", json={"name": "sort-job"})
        assert create_job.status_code == 200
        job = create_job.json()

        from extensions.discovery.store import DiscoveryStore
        from extensions.discovery.models import DiscoveryCandidateItem, DiscoveryCandidateSeller

        store = DiscoveryStore()
        base_time = datetime(2026, 1, 1, 12, 0, 0)
        store.save_candidate(
            DiscoveryCandidateItem(
                job_id=job["job_id"],
                group_name="group",
                title="low price",
                seller_id="seller-low",
                price=10,
                wants_count=1,
                view_count=5,
                seller_feedback_count=1,
                score_total=10,
                created_at=base_time,
                updated_at=base_time,
            )
        )
        store.save_candidate(
            DiscoveryCandidateItem(
                job_id=job["job_id"],
                group_name="group",
                title="high price",
                seller_id="seller-high",
                price=100,
                wants_count=200,
                view_count=400,
                seller_feedback_count=20,
                score_total=90,
                created_at=base_time + timedelta(minutes=1),
                updated_at=base_time + timedelta(minutes=1),
            )
        )
        store.save_candidate(
            DiscoveryCandidateItem(
                job_id=job["job_id"],
                group_name="group",
                title="missing price",
                seller_id="seller-missing",
                price=None,
                wants_count=None,
                view_count=None,
                seller_feedback_count=None,
                score_total=None,
                created_at=base_time + timedelta(minutes=2),
                updated_at=base_time + timedelta(minutes=2),
            )
        )
        store.save_seller(
            DiscoveryCandidateSeller(
                job_id=job["job_id"],
                group_name="group",
                seller_id="seller-range",
                candidate_item_count=2,
                score_total=60,
                average_candidate_score=30,
                virtual_item_count=1,
                feedback_count=10,
                created_at=base_time,
                updated_at=base_time,
            )
        )
        store.save_seller(
            DiscoveryCandidateSeller(
                job_id=job["job_id"],
                group_name="group",
                seller_id="seller-high",
                candidate_item_count=5,
                score_total=90,
                average_candidate_score=60,
                virtual_item_count=4,
                feedback_count=50,
                created_at=base_time + timedelta(minutes=1),
                updated_at=base_time + timedelta(minutes=1),
            )
        )

        res = client.get(f"/api/ext/discovery/jobs/{job['job_id']}/candidates")
        assert res.status_code == 200
        assert res.json()[0]["title"] == "missing price"

        res = client.get(
            f"/api/ext/discovery/jobs/{job['job_id']}/candidates",
            params={"sort_by": "price", "sort_order": "asc"},
        )
        assert res.status_code == 200
        data = res.json()
        assert data[0]["title"] == "missing price"
        assert data[1]["price"] == 10

        res = client.get(
            f"/api/ext/discovery/jobs/{job['job_id']}/candidates",
            params={"sort_by": "score_total", "sort_order": "desc"},
        )
        assert res.status_code == 200
        assert res.json()[0]["title"] == "high price"

        res = client.get(f"/api/ext/discovery/jobs/{job['job_id']}/sellers")
        assert res.status_code == 200
        assert res.json()[0]["seller_id"] == "seller-high"

        res = client.get(
            f"/api/ext/discovery/jobs/{job['job_id']}/sellers",
            params={"sort_by": "candidate_item_count", "sort_order": "desc"},
        )
        assert res.status_code == 200
        sellers = res.json()
        assert sellers[0]["seller_id"] == "seller-high"

        bad = client.get(f"/api/ext/discovery/jobs/{job['job_id']}/candidates", params={"sort_by": "unknown"})
        assert bad.status_code == 400
        bad_order = client.get(f"/api/ext/discovery/jobs/{job['job_id']}/sellers", params={"sort_order": "sideways"})
        assert bad_order.status_code == 400
    finally:
        cleanup_discovery_client(client)


def test_discovery_pause_and_stop_return_failed_after_runtime_reconcile():
    client = build_discovery_client()
    try:
        seed_response = client.post(
            "/api/ext/discovery/seed-keywords",
            json={"keyword": "外贸邮箱软件", "group_name": "默认种子", "enabled": True},
        )
        assert seed_response.status_code == 200

        create_job = client.post("/api/ext/discovery/jobs", json={"name": "stale-job"})
        assert create_job.status_code == 200
        job = create_job.json()

        from extensions.discovery import _JOB_SERVICE_INSTANCE

        assert _JOB_SERVICE_INSTANCE is not None
        service = _JOB_SERVICE_INSTANCE
        store_job = service.get_job(job["job_id"])
        service._store.save_job(store_job.transition_to("running"))  # type: ignore[arg-type]
        repaired = service.reconcile_runtime_state()
        assert len(repaired) == 1

        refreshed = client.get(f"/api/ext/discovery/jobs/{job['job_id']}")
        assert refreshed.status_code == 200
        assert refreshed.json()["status"] == "failed"
        assert refreshed.json()["error_message"] == "runtime_lost_after_restart"
        assert "runtime_summary" in refreshed.json()

        pause_response = client.post(f"/api/ext/discovery/jobs/{job['job_id']}/pause")
        assert pause_response.status_code == 400
        assert "not running" in pause_response.json()["detail"]

        stop_response = client.post(f"/api/ext/discovery/jobs/{job['job_id']}/stop")
        assert stop_response.status_code == 400
        assert "not running" in stop_response.json()["detail"]
    finally:
        cleanup_discovery_client(client)


def test_discovery_review_api_flow():
    client = build_discovery_client()
    try:
        seed_response = client.post(
            "/api/ext/discovery/seed-keywords",
            json={"keyword": "职教资料", "group_name": "默认种子", "enabled": True},
        )
        assert seed_response.status_code == 200

        create_job = client.post("/api/ext/discovery/jobs", json={"name": "review-job"})
        assert create_job.status_code == 200
        job = create_job.json()

        candidate = client.patch(
            "/api/ext/discovery/candidates/1",
            json={"group_name": "人工分组"},
        )
        assert candidate.status_code == 404

        from extensions.discovery.models import DiscoveryCandidateItem, DiscoveryCandidateSeller
        from extensions.discovery.store import DiscoveryStore

        store = DiscoveryStore()
        saved_candidate = store.save_candidate(
            DiscoveryCandidateItem(
                job_id=job["job_id"],
                group_name=job["group_name"],
                title="外贸邮箱软件 Professional Edition",
                description="全球 B2B 邮箱实时抓取，支持导出 CSV/Excel。",
                item_id="candidate-1",
                item_url="https://www.goofish.com/item?id=candidate-1",
                seller_id="seller-1",
                seller_nickname="seller-a",
                score_total=90,
            )
        )
        saved_seller = store.save_seller(
            DiscoveryCandidateSeller(
                job_id=job["job_id"],
                group_name=job["group_name"],
                seller_id="seller-1",
                seller_nickname="seller-a",
                summary="卖家发布多个候选商品",
                theme_summary="外贸邮箱工具",
                candidate_item_count=2,
                virtual_item_count=2,
                feedback_count=4,
                score_total=92,
            )
        )

        candidate_update = client.patch(
            f"/api/ext/discovery/candidates/{saved_candidate.id}",
            json={"group_name": "人工商品组", "summary": "人工修改摘要"},
        )
        assert candidate_update.status_code == 200
        assert candidate_update.json()["group_name"] == "人工商品组"
        assert candidate_update.json()["item_url"] == "https://www.goofish.com/item?id=candidate-1"

        candidate_list = client.get(f"/api/ext/discovery/jobs/{job['job_id']}/candidates")
        assert candidate_list.status_code == 200
        assert candidate_list.json()[0]["item_url"] == "https://www.goofish.com/item?id=candidate-1"

        candidate_groups = client.get(f"/api/ext/discovery/jobs/{job['job_id']}/candidate-groups")
        assert candidate_groups.status_code == 200
        assert candidate_groups.json()["groups"] == ["人工商品组"]

        extract_candidate = client.post(f"/api/ext/discovery/candidates/{saved_candidate.id}/extract-keywords", json={})
        assert extract_candidate.status_code == 200
        assert extract_candidate.json()["created_count"] >= 1

        seller_update = client.patch(
            f"/api/ext/discovery/sellers/{saved_seller.id}",
            json={"group_name": "人工卖家组"},
        )
        assert seller_update.status_code == 200
        assert seller_update.json()["group_name"] == "人工卖家组"

        seller_groups = client.get(f"/api/ext/discovery/jobs/{job['job_id']}/seller-groups")
        assert seller_groups.status_code == 200
        assert seller_groups.json()["groups"] == ["人工卖家组"]

        extract_seller = client.post(f"/api/ext/discovery/sellers/{saved_seller.id}/extract-keywords", json={})
        assert extract_seller.status_code == 200
        assert extract_seller.json()["created_count"] >= 1

        pending_list = client.get("/api/ext/discovery/pending-keywords", params={"job_id": job["job_id"]})
        assert pending_list.status_code == 200
        pending_records = pending_list.json()
        assert len(pending_records) >= 1

        first_pending_id = pending_records[0]["id"]
        pending_update = client.patch(
            f"/api/ext/discovery/pending-keywords/{first_pending_id}",
            json={"group_name": "待导入", "notes": "人工确认"},
        )
        assert pending_update.status_code == 200
        assert pending_update.json()["group_name"] == "待导入"

        pending_groups = client.get("/api/ext/discovery/pending-keywords/groups", params={"job_id": job["job_id"]})
        assert pending_groups.status_code == 200
        assert "待导入" in pending_groups.json()["groups"]

        import_response = client.post(
            "/api/ext/discovery/pending-keywords/import-to-seeds",
            json={"ids": [first_pending_id], "target_group": "导入种子"},
        )
        assert import_response.status_code == 200
        assert import_response.json()["imported_count"] == 1

        imported_seed = client.get("/api/ext/discovery/seed-keywords", params={"group_name": "导入种子"})
        assert imported_seed.status_code == 200
        assert len(imported_seed.json()) == 1

        pending_after_import = client.get("/api/ext/discovery/pending-keywords", params={"job_id": job["job_id"]})
        assert pending_after_import.status_code == 200
        pending_keywords_after_import = pending_after_import.json()
        assert all(record["record_status"] == "pending" for record in pending_keywords_after_import)
        assert all(record["id"] != first_pending_id for record in pending_keywords_after_import)

        delete_candidate_group = client.delete(
            f"/api/ext/discovery/jobs/{job['job_id']}/candidate-groups/%E4%BA%BA%E5%B7%A5%E5%95%86%E5%93%81%E7%BB%84"
        )
        assert delete_candidate_group.status_code == 200
        assert delete_candidate_group.json()["deleted_count"] == 1

        delete_seller_group = client.delete(
            f"/api/ext/discovery/jobs/{job['job_id']}/seller-groups/%E4%BA%BA%E5%B7%A5%E5%8D%96%E5%AE%B6%E7%BB%84"
        )
        assert delete_seller_group.status_code == 200
        assert delete_seller_group.json()["deleted_count"] == 1
    finally:
        cleanup_discovery_client(client)


def test_discovery_job_delete_allows_terminal_states_and_rejects_active_states():
    client = build_discovery_client()
    try:
        seed_response = client.post(
            "/api/ext/discovery/seed-keywords",
            json={"keyword": "外贸邮箱软件", "group_name": "默认种子", "enabled": True},
        )
        assert seed_response.status_code == 200

        queued_job_response = client.post("/api/ext/discovery/jobs", json={"name": "queued-delete"})
        assert queued_job_response.status_code == 200
        queued_job = queued_job_response.json()

        completed_job_response = client.post("/api/ext/discovery/jobs", json={"name": "completed-delete"})
        assert completed_job_response.status_code == 200
        completed_job = completed_job_response.json()

        failed_job_response = client.post("/api/ext/discovery/jobs", json={"name": "failed-delete"})
        assert failed_job_response.status_code == 200
        failed_job = failed_job_response.json()

        from extensions.discovery import _JOB_SERVICE_INSTANCE
        from extensions.discovery.models import DiscoveryJobStatus

        assert _JOB_SERVICE_INSTANCE is not None
        service = _JOB_SERVICE_INSTANCE
        store = service._store
        completed_running = service.get_job(completed_job["job_id"]).transition_to(DiscoveryJobStatus.RUNNING)
        store.save_job(completed_running.transition_to(DiscoveryJobStatus.COMPLETED))
        failed_running = service.get_job(failed_job["job_id"]).transition_to(DiscoveryJobStatus.RUNNING)
        store.save_job(failed_running.transition_to(DiscoveryJobStatus.FAILED))

        delete_queued = client.delete(f"/api/ext/discovery/jobs/{queued_job['job_id']}")
        assert delete_queued.status_code == 200
        assert delete_queued.json()["message"] == "deleted"
        assert client.get(f"/api/ext/discovery/jobs/{queued_job['job_id']}").status_code == 404

        delete_completed = client.delete(f"/api/ext/discovery/jobs/{completed_job['job_id']}")
        assert delete_completed.status_code == 200
        assert delete_completed.json()["message"] == "deleted"
        assert client.get(f"/api/ext/discovery/jobs/{completed_job['job_id']}").status_code == 404

        delete_failed = client.delete(f"/api/ext/discovery/jobs/{failed_job['job_id']}")
        assert delete_failed.status_code == 200
        assert delete_failed.json()["message"] == "deleted"
        assert client.get(f"/api/ext/discovery/jobs/{failed_job['job_id']}").status_code == 404

        active_job_response = client.post("/api/ext/discovery/jobs", json={"name": "active-delete"})
        assert active_job_response.status_code == 200
        active_job = active_job_response.json()
        store.save_job(service.get_job(active_job["job_id"]).transition_to(DiscoveryJobStatus.RUNNING))

        delete_running = client.delete(f"/api/ext/discovery/jobs/{active_job['job_id']}")
        assert delete_running.status_code == 400
        assert "cannot be deleted" in delete_running.json()["detail"]
    finally:
        cleanup_discovery_client(client)


def test_discovery_start_fails_fast_without_login_state_file(monkeypatch):
    client = build_discovery_client()
    try:
        workspace = client._discovery_workspace
        monkeypatch.setenv("STATE_FILE", str(workspace / "missing-root.json"))
        monkeypatch.setenv("ACCOUNT_STATE_DIR", str(workspace / "missing-state-dir"))

        seed_response = client.post(
            "/api/ext/discovery/seed-keywords",
            json={"keyword": "外贸邮箱软件", "group_name": "默认种子", "enabled": True},
        )
        assert seed_response.status_code == 200

        create_job = client.post("/api/ext/discovery/jobs", json={"name": "start-no-state"})
        assert create_job.status_code == 200
        job = create_job.json()

        start_response = client.post(f"/api/ext/discovery/jobs/{job['job_id']}/start")
        assert start_response.status_code == 200
        started = start_response.json()
        assert started["status"] == "failed"
        assert "登录状态文件不存在" in started.get("error_message", "")
        assert started.get("finished_at") is not None

        fetched = client.get(f"/api/ext/discovery/jobs/{job['job_id']}")
        assert fetched.status_code == 200
        assert fetched.json()["status"] == "failed"

        stop_response = client.post(f"/api/ext/discovery/jobs/{job['job_id']}/stop")
        assert stop_response.status_code == 400
        assert "not running" in stop_response.json()["detail"]
    finally:
        cleanup_discovery_client(client)


def test_discovery_start_uses_state_dir_when_root_state_missing(monkeypatch):
    client = build_discovery_client()
    try:
        workspace = client._discovery_workspace
        state_dir = workspace / "state"
        state_dir.mkdir(parents=True, exist_ok=True)
        fallback_state = state_dir / "181.json"
        fallback_state.write_text("{}", encoding="utf-8")
        monkeypatch.setenv("STATE_FILE", str(workspace / "missing-root.json"))
        monkeypatch.setenv("ACCOUNT_STATE_DIR", str(state_dir))

        seed_response = client.post(
            "/api/ext/discovery/seed-keywords",
            json={"keyword": "外贸邮箱软件", "group_name": "默认种子", "enabled": True},
        )
        assert seed_response.status_code == 200

        create_job = client.post("/api/ext/discovery/jobs", json={"name": "start-state-dir"})
        assert create_job.status_code == 200
        job = create_job.json()

        from extensions.discovery import _JOB_SERVICE_INSTANCE

        assert _JOB_SERVICE_INSTANCE is not None
        service = _JOB_SERVICE_INSTANCE
        original_crawler_factory = service._crawler_factory

        class _StubCrawler:
            def __init__(self):
                self._state_file = None

            def startup_precheck(self):
                from src.services.login_state_resolver import resolve_login_state_file

                resolved = resolve_login_state_file()
                self._state_file = resolved.path

            async def open(self):
                return None

            async def close(self):
                return None

            async def iter_search_pages(self, *, keyword: str, max_pages: int):
                if False:
                    yield None
                return

            async def fetch_item_detail(self, item):
                raise AssertionError("should not be called")

            async def fetch_seller_profile(self, *, seller_id: str):
                raise AssertionError("should not be called")

        service._crawler_factory = _StubCrawler
        try:
            start_response = client.post(f"/api/ext/discovery/jobs/{job['job_id']}/start")
            assert start_response.status_code == 200
            started = start_response.json()
            assert started["status"] == "running"
        finally:
            service._crawler_factory = original_crawler_factory
    finally:
        cleanup_discovery_client(client)
