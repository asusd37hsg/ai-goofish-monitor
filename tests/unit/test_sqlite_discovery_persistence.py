import shutil
import sqlite3
import uuid
from pathlib import Path

from extensions.discovery.models import (
    DiscoveryBlacklistKeyword,
    DiscoveryCandidateItem,
    DiscoveryCandidateSeller,
    DiscoveryJob,
    DiscoveryJobStatus,
    DiscoveryRecordStatus,
    DiscoveryPendingKeyword,
    DiscoverySeedKeyword,
)
from extensions.discovery.store import DiscoveryStore
from src.infrastructure.persistence.sqlite_bootstrap import bootstrap_sqlite_storage
from src.infrastructure.persistence.sqlite_connection import sqlite_connection


def _build_workspace(name: str) -> Path:
    path = Path("tests/.tmp/discovery") / f"{name}-{uuid.uuid4().hex}"
    path.mkdir(parents=True, exist_ok=True)
    return path


def test_discovery_schema_bootstrap_creates_tables():
    workspace = _build_workspace("schema")
    db_path = workspace / "app.sqlite3"

    bootstrap_sqlite_storage(str(db_path))

    with sqlite_connection(str(db_path)) as conn:
        tables = {
            row["name"]
            for row in conn.execute(
                "SELECT name FROM sqlite_master WHERE type = 'table'"
            ).fetchall()
        }

    assert "discovery_jobs" in tables
    assert "discovery_candidates" in tables
    assert "discovery_sellers" in tables
    assert "discovery_seed_keywords" in tables
    assert "discovery_blacklist_keywords" in tables
    assert "discovery_pending_keywords" in tables
    shutil.rmtree(workspace, ignore_errors=True)


def test_discovery_schema_bootstrap_adds_job_config_override_snapshot_column():
    workspace = _build_workspace("schema-job-overrides-column")
    db_path = workspace / "app.sqlite3"

    bootstrap_sqlite_storage(str(db_path))

    with sqlite_connection(str(db_path)) as conn:
        columns = {
            row["name"]
            for row in conn.execute("PRAGMA table_info(discovery_jobs)").fetchall()
        }

    assert "config_overrides_snapshot_json" in columns
    shutil.rmtree(workspace, ignore_errors=True)


def test_discovery_store_can_insert_query_and_delete_records():
    workspace = _build_workspace("store-crud")
    db_path = workspace / "app.sqlite3"
    store = DiscoveryStore(str(db_path))

    job = store.save_job(
        DiscoveryJob(
            job_id="job-1",
            job_name="job-1",
            status=DiscoveryJobStatus.QUEUED,
            runtime_summary={"search_items_seen": 3, "reject_reasons": {"stage1": {"blacklist exclude: 激活码": 1}}},
            config_snapshot={"threshold": 70},
            config_overrides_snapshot={"limits": {"pages_per_seed": 2}},
            seed_keywords_snapshot=["影视", "资料"],
        )
    )
    candidate = store.save_candidate(
        DiscoveryCandidateItem(
            job_id="job-1",
            group_name="job-1",
            title="影视仓合集",
            item_id="item-1",
            seller_id="seller-1",
            score_total=81,
        )
    )
    seller = store.save_seller(
        DiscoveryCandidateSeller(
            job_id="job-1",
            group_name="job-1",
            seller_id="seller-1",
            candidate_item_count=3,
            score_total=88,
        )
    )
    seed = store.save_seed_keyword(
        DiscoverySeedKeyword(keyword="影视软件", group_name="默认种子")
    )
    blacklist = store.save_blacklist_keyword(
        DiscoveryBlacklistKeyword(keyword="激活码", group_name="默认排除词")
    )
    pending = store.save_pending_keyword(
        DiscoveryPendingKeyword(
            job_id="job-1",
            keyword="教师资料",
            group_name="待审核关键词",
            source_record_type="candidate",
            source_record_id=candidate.id,
        )
    )

    assert job.id is not None
    assert candidate.id is not None
    assert seller.id is not None
    assert seed.id is not None
    assert blacklist.id is not None
    assert pending.id is not None

    loaded_job = store.get_job("job-1")
    assert loaded_job is not None
    assert loaded_job.seed_keywords_snapshot == ["影视", "资料"]
    assert loaded_job.runtime_summary["search_items_seen"] == 3
    assert loaded_job.runtime_summary["reject_reasons"]["stage1"]["blacklist exclude: 激活码"] == 1
    assert loaded_job.config_overrides_snapshot == {"limits": {"pages_per_seed": 2}}
    assert len(store.list_candidates(job_id="job-1")) == 1
    assert len(store.list_sellers(job_id="job-1")) == 1
    assert len(store.list_seed_keywords()) == 1
    assert len(store.list_blacklist_keywords()) == 1
    assert len(store.list_pending_keywords(job_id="job-1")) == 1

    assert store.delete_candidate(candidate.id) is True
    assert store.delete_seller(seller.id) is True
    assert store.delete_seed_keyword(seed.id) is True
    assert store.delete_blacklist_keyword(blacklist.id) is True
    assert store.delete_pending_keyword(pending.id) is True
    assert store.delete_job("job-1") is True
    shutil.rmtree(workspace, ignore_errors=True)


def test_discovery_candidate_persistence_round_trip_preserves_new_score_breakdown_and_ai_evidence():
    workspace = _build_workspace("candidate-round-trip")
    db_path = workspace / "app.sqlite3"
    store = DiscoveryStore(str(db_path))
    store.save_job(DiscoveryJob(job_id="job-round-trip", job_name="job-round-trip"))

    saved = store.save_candidate(
        DiscoveryCandidateItem(
            job_id="job-round-trip",
            group_name="job-round-trip",
            title="外贸邮箱软件",
            item_id="item-round-trip",
            seller_id="seller-round-trip",
            is_virtual=True,
            is_copyable=True,
            has_demand=True,
            price_pass=True,
            score_total=92,
            score_breakdown={
                "wants": 24.0,
                "virtual": 20.0,
                "copyable": 18.0,
                "views": 12.0,
                "price": 7.0,
            },
            reason_payload={
                "ai": {
                    "evidence": {
                        "virtual": "标题和描述强调软件包交付",
                        "copyable": "同一份资源可重复发货",
                    }
                }
            },
        )
    )

    loaded = store.list_candidates(job_id="job-round-trip")[0]
    assert loaded.id == saved.id
    assert loaded.score_breakdown == {
        "wants": 24.0,
        "virtual": 20.0,
        "copyable": 18.0,
        "views": 12.0,
        "price": 7.0,
    }
    assert loaded.reason_payload["ai"]["evidence"]["virtual"] == "标题和描述强调软件包交付"
    assert loaded.reason_payload["ai"]["evidence"]["copyable"] == "同一份资源可重复发货"
    shutil.rmtree(workspace, ignore_errors=True)


def test_discovery_seller_persistence_round_trip_preserves_new_raw_payload_fields():
    workspace = _build_workspace("seller-round-trip")
    db_path = workspace / "app.sqlite3"
    store = DiscoveryStore(str(db_path))
    store.save_job(DiscoveryJob(job_id="job-seller-round-trip", job_name="job-seller-round-trip"))

    saved = store.save_seller(
        DiscoveryCandidateSeller(
            job_id="job-seller-round-trip",
            group_name="job-seller-round-trip",
            seller_id="seller-1",
            candidate_item_count=3,
            virtual_item_count=3,
            feedback_count=10,
            average_candidate_score=91,
            score_total=85,
            score_breakdown={
                "candidate_count": 32.0,
                "average_score": 25.0,
                "virtual_inventory": 20.0,
                "feedback_count": 7.0,
            },
            raw_payload={
                "source_candidate_ids": [1, 2],
                "accepted_candidate_ids": [1, 2, 3],
                "seller_item_count_scanned": 4,
                "seller_item_count_expanded": 1,
                "virtual_inventory_share": 100.0,
            },
        )
    )

    loaded = store.list_sellers(job_id="job-seller-round-trip")[0]
    assert loaded.id == saved.id
    assert loaded.score_breakdown == {
        "candidate_count": 32.0,
        "average_score": 25.0,
        "virtual_inventory": 20.0,
        "feedback_count": 7.0,
    }
    assert loaded.raw_payload["source_candidate_ids"] == [1, 2]
    assert loaded.raw_payload["accepted_candidate_ids"] == [1, 2, 3]
    assert loaded.raw_payload["seller_item_count_scanned"] == 4
    assert loaded.raw_payload["seller_item_count_expanded"] == 1
    assert loaded.raw_payload["virtual_inventory_share"] == 100.0
    shutil.rmtree(workspace, ignore_errors=True)


def test_discovery_keyword_unique_constraint_is_enforced():
    workspace = _build_workspace("seed-unique")
    db_path = workspace / "app.sqlite3"
    store = DiscoveryStore(str(db_path))
    store.save_seed_keyword(DiscoverySeedKeyword(keyword="影视软件", group_name="默认种子"))

    try:
        store.save_seed_keyword(DiscoverySeedKeyword(keyword=" 影视软件 ", group_name="默认种子"))
    except sqlite3.IntegrityError:
        shutil.rmtree(workspace, ignore_errors=True)
        return

    raise AssertionError("同规范化关键词应触发唯一约束")


def test_discovery_keyword_unique_constraint_is_scoped_by_group():
    workspace = _build_workspace("seed-unique-group")
    db_path = workspace / "app.sqlite3"
    store = DiscoveryStore(str(db_path))

    first = store.save_seed_keyword(DiscoverySeedKeyword(keyword="影视软件", group_name="默认种子"))
    second = store.save_seed_keyword(DiscoverySeedKeyword(keyword="影视软件", group_name="扩展种子"))

    assert first.id is not None
    assert second.id is not None
    assert len(store.list_seed_keywords()) == 2
    shutil.rmtree(workspace, ignore_errors=True)


def test_discovery_store_can_manage_keyword_groups_and_import_export():
    workspace = _build_workspace("seed-group-import")
    db_path = workspace / "app.sqlite3"
    store = DiscoveryStore(str(db_path))

    imported = store.import_seed_keywords(
        text="影视软件\n\n  影视软件  \n资料包\n",
        group_name="默认种子",
        enabled=True,
        notes="批量导入",
    )

    assert imported["created_count"] == 2
    assert imported["ignored_empty_count"] == 1
    assert imported["ignored_duplicate_count"] == 1
    assert imported["ignored_existing_count"] == 0
    assert store.list_seed_keyword_groups() == ["默认种子"]
    assert store.export_seed_keywords(group_name="默认种子").splitlines() == ["影视软件", "资料包"]

    deleted_count = store.delete_seed_keyword_group("默认种子")
    assert deleted_count == 2
    assert store.list_seed_keywords() == []
    shutil.rmtree(workspace, ignore_errors=True)


def test_discovery_blacklist_store_round_trip_preserves_basic_fields():
    workspace = _build_workspace("blacklist-round-trip")
    db_path = workspace / "app.sqlite3"
    store = DiscoveryStore(str(db_path))

    record = store.save_blacklist_keyword(
        DiscoveryBlacklistKeyword(
            keyword="激活码",
            group_name="默认排除词",
            notes="人工维护",
        )
    )

    loaded = store.get_blacklist_keyword(record.id)
    assert loaded is not None
    assert loaded.keyword == "激活码"
    assert loaded.group_name == "默认排除词"
    assert loaded.notes == "人工维护"
    shutil.rmtree(workspace, ignore_errors=True)


def test_discovery_blacklist_table_starts_empty_without_defaults():
    workspace = _build_workspace("blacklist-empty")
    db_path = workspace / "app.sqlite3"
    store = DiscoveryStore(str(db_path))

    assert store.list_blacklist_keywords() == []
    assert store.list_blacklist_keyword_groups() == []
    shutil.rmtree(workspace, ignore_errors=True)


def test_discovery_pending_keyword_unique_constraint_is_enforced():
    workspace = _build_workspace("pending-unique")
    db_path = workspace / "app.sqlite3"
    store = DiscoveryStore(str(db_path))
    store.save_job(DiscoveryJob(job_id="job-1", job_name="job-1"))
    store.save_pending_keyword(
        DiscoveryPendingKeyword(
            job_id="job-1",
            keyword="教师资料",
            group_name="待审核关键词",
            source_type="item",
            source_record_type="candidate",
            source_record_id=1,
        )
    )

    try:
        store.save_pending_keyword(
            DiscoveryPendingKeyword(
                job_id="job-1",
                keyword=" 教师资料 ",
                group_name="待审核关键词",
                source_type="item",
                source_record_type="candidate",
                source_record_id=1,
            )
        )
    except sqlite3.IntegrityError:
        shutil.rmtree(workspace, ignore_errors=True)
        return

    raise AssertionError("同来源待审关键词应触发唯一约束")


def test_discovery_store_can_manage_candidate_seller_pending_groups_and_import():
    workspace = _build_workspace("review-flow")
    db_path = workspace / "app.sqlite3"
    store = DiscoveryStore(str(db_path))
    store.save_job(DiscoveryJob(job_id="job-review", job_name="job-review"))

    candidate = store.save_candidate(
        DiscoveryCandidateItem(
            job_id="job-review",
            group_name="job-review",
            title="外贸邮箱软件",
            item_id="item-2",
            seller_id="seller-2",
            summary="原摘要",
            score_total=88,
        )
    )
    seller = store.save_seller(
        DiscoveryCandidateSeller(
            job_id="job-review",
            group_name="job-review",
            seller_id="seller-2",
            seller_nickname="seller-2",
            summary="卖家摘要",
            candidate_item_count=2,
            score_total=91,
        )
    )
    pending = store.save_pending_keyword(
        DiscoveryPendingKeyword(
            job_id="job-review",
            keyword="邮箱工具",
            group_name="待审核关键词",
            source_type="item",
            source_record_type="candidate_item",
            source_record_id=candidate.id,
        )
    )

    updated_candidate = store.save_candidate(candidate.model_copy(update={"group_name": "人工分组", "summary": "新摘要"}))
    updated_seller = store.save_seller(seller.model_copy(update={"group_name": "卖家分组"}))
    updated_pending = store.save_pending_keyword(pending.model_copy(update={"group_name": "待导入", "notes": "人工备注"}))

    assert updated_candidate.group_name == "人工分组"
    assert updated_candidate.summary == "新摘要"
    assert updated_seller.group_name == "卖家分组"
    assert updated_pending.group_name == "待导入"
    assert updated_pending.notes == "人工备注"

    assert store.list_candidate_groups(job_id="job-review") == ["人工分组"]
    assert store.list_seller_groups(job_id="job-review") == ["卖家分组"]
    assert store.list_pending_keyword_groups(job_id="job-review") == ["待导入"]

    imported = store.import_pending_keywords_to_seeds(
        record_ids=[pending.id],
        target_group="导入种子",
    )
    assert imported["imported_count"] == 1
    assert imported["skipped_count"] == 0
    assert len(imported["records"]) == 1

    reloaded_pending = store.get_pending_keyword(pending.id)
    assert reloaded_pending is not None
    assert reloaded_pending.record_status == DiscoveryRecordStatus.IMPORTED

    seeds = store.list_seed_keywords(group_name="导入种子")
    assert len(seeds) == 1
    assert seeds[0].keyword == "邮箱工具"

    skipped = store.import_pending_keywords_to_seeds(
        record_ids=[pending.id],
        target_group="导入种子",
    )
    assert skipped["imported_count"] == 0
    assert skipped["skipped_count"] == 1

    assert store.delete_candidate_group(job_id="job-review", group_name="人工分组") == 1
    assert store.delete_seller_group(job_id="job-review", group_name="卖家分组") == 1
    assert store.delete_pending_keyword_group(job_id="job-review", group_name="待导入", record_status=None) == 1
    shutil.rmtree(workspace, ignore_errors=True)


def test_incompatible_legacy_discovery_tables_are_backed_up_and_recreated():
    workspace = _build_workspace("legacy-migrate")
    db_path = workspace / "app.sqlite3"

    with sqlite_connection(str(db_path)) as conn:
        conn.execute(
            """
            CREATE TABLE discovery_candidates (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                run_id TEXT NOT NULL,
                title TEXT NOT NULL
            )
            """
        )
        conn.commit()

    bootstrap_sqlite_storage(str(db_path))

    with sqlite_connection(str(db_path)) as conn:
        tables = {
            row["name"]
            for row in conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table'"
            ).fetchall()
        }
        columns = {
            row["name"]
            for row in conn.execute("PRAGMA table_info(discovery_candidates)").fetchall()
        }

    assert "discovery_candidates" in tables
    assert any(name.startswith("discovery_candidates__legacy_backup_") for name in tables)
    assert "group_name" in columns
    assert "record_status" in columns
    shutil.rmtree(workspace, ignore_errors=True)


def test_discovery_job_delete_cascades_related_rows():
    workspace = _build_workspace("job-delete-cascade")
    db_path = workspace / "app.sqlite3"
    store = DiscoveryStore(str(db_path))

    job = store.save_job(
        DiscoveryJob(
            job_id="job-delete-cascade",
            job_name="job-delete-cascade",
            status=DiscoveryJobStatus.QUEUED,
            config_snapshot={},
            seed_keywords_snapshot=[],
        )
    )
    candidate = store.save_candidate(
        DiscoveryCandidateItem(
            job_id=job.job_id,
            group_name=job.group_name or job.job_name,
            title="外贸邮箱软件",
            item_id="item-delete-cascade",
            seller_id="seller-delete-cascade",
            score_total=91,
        )
    )
    seller = store.save_seller(
        DiscoveryCandidateSeller(
            job_id=job.job_id,
            group_name=job.group_name or job.job_name,
            seller_id="seller-delete-cascade",
            candidate_item_count=1,
            score_total=93,
        )
    )
    pending = store.save_pending_keyword(
        DiscoveryPendingKeyword(
            job_id=job.job_id,
            keyword="外贸邮箱",
            group_name="待审关键词",
            source_type="item",
            source_record_type="candidate_item",
            source_record_id=candidate.id,
        )
    )

    assert candidate.id is not None
    assert seller.id is not None
    assert pending.id is not None

    assert store.delete_job(job.job_id) is True
    assert store.get_job(job.job_id) is None
    assert store.list_candidates(job_id=job.job_id) == []
    assert store.list_sellers(job_id=job.job_id) == []
    assert store.list_pending_keywords(job_id=job.job_id) == []
    shutil.rmtree(workspace, ignore_errors=True)
