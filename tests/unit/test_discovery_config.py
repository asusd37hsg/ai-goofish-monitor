import json
import shutil
import uuid
from pathlib import Path

from extensions.discovery.config import (
    DiscoveryConfig,
    load_discovery_config,
    migrate_discovery_config_payload,
    save_discovery_config,
)
from src.infrastructure.config.discovery_config_store import (
    load_discovery_config_payload,
    save_discovery_config_payload,
)


def _build_workspace(name: str) -> Path:
    path = Path("tests/.tmp/discovery") / f"{name}-{uuid.uuid4().hex}"
    path.mkdir(parents=True, exist_ok=True)
    return path


def test_discovery_config_store_can_persist_payload():
    workspace = _build_workspace("config-envelope")
    config_path = workspace / "config.json"

    save_discovery_config_payload(
        {
            "enabled": True,
            "thresholds": {"candidate_item_score_min": 75},
        },
        str(config_path),
    )

    document = json.loads(config_path.read_text(encoding="utf-8"))
    assert document["discovery"]["thresholds"]["candidate_item_score_min"] == 75
    shutil.rmtree(workspace, ignore_errors=True)


def test_discovery_config_loads_defaults_and_overrides():
    workspace = _build_workspace("config-load")
    config_path = workspace / "config.json"
    save_discovery_config(
        DiscoveryConfig(
            thresholds={"candidate_item_score_min": 85, "seller_mining_source_score_min": 95, "min_price": 6},
            weights={
                "item": {"wants": 28, "virtual": 20, "copyable": 18, "demand": 14, "price": 20},
                "seller": {"candidate_count": 45, "average_score": 25, "virtual_inventory": 20, "feedback_count": 10},
            },
            bands={"item": {"views": [{"min": 1000, "max": 9999, "score": 9}]}},
            limits={"pages_per_seed": 2, "max_seller_items_to_scan": 30},
        ),
        str(config_path),
    )

    loaded = load_discovery_config(str(config_path))
    defaulted = load_discovery_config(str(workspace / "missing.json"))

    assert loaded.thresholds.candidate_item_score_min == 85
    assert loaded.thresholds.seller_mining_source_score_min == 95
    assert loaded.thresholds.min_price == 6
    assert loaded.weights.item.wants == 28
    assert loaded.weights.seller.candidate_count == 45
    assert len(loaded.bands.item.views) == 1
    assert loaded.bands.item.views[0].score == 9
    assert loaded.limits.pages_per_seed == 2
    assert loaded.limits.max_seller_items_to_scan == 30
    assert defaulted.thresholds.candidate_item_score_min == 75
    assert defaulted.thresholds.candidate_seller_score_min == 80
    assert defaulted.thresholds.seller_mining_source_score_min == 90
    assert defaulted.thresholds.min_views == 500
    assert defaulted.score_mode == "percent"
    assert defaulted.weights.item.wants == 32
    assert defaulted.weights.seller.average_score == 30
    assert defaulted.levels.item.virtual.clear == 100
    assert defaulted.bands.item.price[2].score == 100
    assert defaulted.bands.item.views[0].score == 40
    assert defaulted.limits.pages_per_seed == 1
    shutil.rmtree(workspace, ignore_errors=True)


def test_discovery_config_loads_legacy_payload_and_backfills_new_sections():
    workspace = _build_workspace("legacy-discovery-config")
    config_path = workspace / "config.json"
    config_path.write_text(
        json.dumps(
            {
                "tasks": [],
                "discovery": {
                    "enabled": True,
                    "thresholds": {
                        "candidate_item_score_min": 82,
                        "candidate_seller_score_min": 76,
                        "min_price": 5,
                        "min_wants": 40,
                        "min_views": 5000,
                        "min_seller_feedback_count": 3,
                    },
                    "limits": {
                        "pages_per_seed": 2,
                    },
                },
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )

    loaded = load_discovery_config(str(config_path))

    assert loaded.thresholds.candidate_item_score_min == 82
    assert loaded.thresholds.candidate_seller_score_min == 76
    assert loaded.thresholds.seller_mining_source_score_min == 90
    assert loaded.thresholds.min_views == 5000
    assert loaded.weights.item.copyable == 18
    assert loaded.score_mode == "percent"
    assert loaded.levels.item.copyable.partial == 50
    assert loaded.bands.item.views[-1].score == 100
    assert loaded.bands.seller.feedback_count[-1].score == 100
    assert loaded.limits.pages_per_seed == 2
    shutil.rmtree(workspace, ignore_errors=True)


def test_discovery_config_migrates_legacy_item_seller_specialization_weight():
    workspace = _build_workspace("legacy-item-seller-specialization")
    config_path = workspace / "config.json"
    config_path.write_text(
        json.dumps(
            {
                "discovery": {
                    "weights": {
                        "item": {
                            "wants": 30,
                            "virtual": 20,
                            "copyable": 18,
                            "demand": 15,
                            "price": 7,
                            "seller_specialization": 10,
                        }
                    },
                    "levels": {
                        "item": {
                            "virtual": {"clear": 20, "probable": 12, "no": 0},
                            "copyable": {"full": 18, "partial": 9, "no": 0},
                            "seller_specialization": {"specialist": 10, "mixed": 5, "none": 0},
                        }
                    },
                }
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )

    loaded = load_discovery_config(str(config_path))

    assert loaded.score_mode == "percent"
    assert loaded.weights.item.wants == 32
    assert loaded.weights.item.virtual == 18
    assert loaded.weights.item.copyable == 18
    assert loaded.weights.item.demand == 14
    assert loaded.weights.item.price == 18
    assert not hasattr(loaded.levels.item, "seller_specialization")
    shutil.rmtree(workspace, ignore_errors=True)


def test_discovery_config_ignores_legacy_item_feedback_bands():
    workspace = _build_workspace("legacy-item-feedback-bands")
    config_path = workspace / "config.json"
    config_path.write_text(
        json.dumps(
            {
                "discovery": {
                    "bands": {
                        "item": {
                            "wants": [{"min": 30, "score": 10}],
                            "views": [{"min": 1000, "score": 9}],
                            "feedback_count": [{"min": 2, "score": 5}],
                            "price": [{"min": 2.01, "score": 2}],
                        }
                    }
                }
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )

    loaded = load_discovery_config(str(config_path))

    assert loaded.bands.item.views[0].score == 9
    assert not hasattr(loaded.bands.item, "feedback_count")
    shutil.rmtree(workspace, ignore_errors=True)


def test_discovery_config_migrates_previous_defaults_to_new_weights_and_percent_scores():
    migrated_payload = migrate_discovery_config_payload(
        {
            "weights": {"item": {"wants": 34, "virtual": 23, "copyable": 20, "demand": 16, "price": 7}},
            "levels": {
                "item": {
                    "virtual": {"clear": 23, "probable": 13.8, "no": 0},
                    "copyable": {"full": 20, "partial": 10, "no": 0},
                }
            },
            "bands": {
                "item": {
                    "wants": [{"min": 30, "score": 11.33}],
                    "views": [{"min": 1000, "score": 10.67}],
                    "price": [{"min": 10, "score": 7}],
                }
            },
        }
    )
    loaded = DiscoveryConfig(**migrated_payload)

    assert loaded.score_mode == "percent"
    assert loaded.weights.item.model_dump() == {
        "wants": 32,
        "virtual": 18,
        "copyable": 18,
        "demand": 14,
        "price": 18,
    }
    assert loaded.levels.item.virtual.clear == 100
    assert loaded.levels.item.virtual.probable == 60
    assert loaded.bands.item.wants[0].score == 33.32
    assert loaded.bands.item.views[0].score == 66.69
    assert loaded.bands.item.price[0].score == 100


def test_discovery_config_defaults_use_new_price_band_percentages():
    config = DiscoveryConfig()

    assert [band.model_dump() for band in config.bands.item.price] == [
        {"min": 2.01, "max": 9.99, "score": 20.0},
        {"min": 10.0, "max": 19.99, "score": 60.0},
        {"min": 20.0, "max": 49.99, "score": 100.0},
        {"min": 50.0, "max": 99.99, "score": 70.0},
        {"min": 100.0, "max": None, "score": 40.0},
    ]


def test_discovery_config_default_band_percentages_do_not_follow_runtime_weights():
    config = DiscoveryConfig(
        weights={
            "item": {"wants": 20, "virtual": 20, "copyable": 20, "demand": 20, "price": 20},
            "seller": {"candidate_count": 25, "average_score": 25, "virtual_inventory": 25, "feedback_count": 25},
        }
    )

    assert [band.score for band in config.bands.item.wants] == [33.32, 60.0, 80.0, 100.0]
    assert [band.score for band in config.bands.item.views] == [40.0, 66.69, 100.0]
    assert [band.score for band in config.bands.item.price] == [20.0, 60.0, 100.0, 70.0, 40.0]
    assert [band.score for band in config.bands.seller.candidate_count] == [25.0, 55.0, 80.0, 100.0]
    assert [band.score for band in config.bands.seller.average_score] == [33.33, 60.0, 83.33, 100.0]
    assert [band.score for band in config.bands.seller.virtual_inventory_share] == [40.0, 70.0, 100.0]
    assert [band.score for band in config.bands.seller.feedback_count] == [40.0, 70.0, 100.0]


def test_discovery_config_rejects_full_item_weight_payload_when_sum_not_one_hundred():
    try:
        DiscoveryConfig(weights={"item": {"wants": 40, "virtual": 20, "copyable": 20, "demand": 10, "price": 20}})
    except ValueError as exc:
        assert "item weights must sum to 100" in str(exc)
        return

    raise AssertionError("完整的 item 权重和不为 100 时应抛错")


def test_discovery_config_rejects_full_seller_weight_payload_when_sum_not_one_hundred():
    try:
        DiscoveryConfig(weights={"seller": {"candidate_count": 50, "average_score": 30, "virtual_inventory": 20, "feedback_count": 20}})
    except ValueError as exc:
        assert "seller weights must sum to 100" in str(exc)
        return

    raise AssertionError("完整的 seller 权重和不为 100 时应抛错")


def test_discovery_config_migration_is_idempotent_for_percent_payload():
    payload = DiscoveryConfig(
        weights={
            "item": {"wants": 32, "virtual": 18, "copyable": 18, "demand": 14, "price": 18},
            "seller": {"candidate_count": 40, "average_score": 30, "virtual_inventory": 20, "feedback_count": 10},
        },
        bands={"item": {"price": [{"min": 10, "score": 100}]}}
    ).model_dump(mode="json")

    migrated = migrate_discovery_config_payload(payload)

    assert migrated == payload


def test_discovery_config_does_not_rescale_percent_payload_when_score_mode_is_missing():
    payload = {
        "weights": {
            "item": {"wants": 32, "virtual": 18, "copyable": 18, "demand": 14, "price": 18},
            "seller": {"candidate_count": 40, "average_score": 30, "virtual_inventory": 20, "feedback_count": 10},
        },
        "levels": {
            "item": {
                "virtual": {"clear": 100.0, "probable": 60.0, "no": 0.0},
                "copyable": {"full": 100.0, "partial": 50.0, "no": 0.0},
            }
        },
        "bands": {
            "item": {
                "wants": [{"min": 30, "score": 33.32}],
                "views": [{"min": 500, "score": 40.0}],
                "price": [
                    {"min": 2.01, "max": 9.99, "score": 20.0},
                    {"min": 10.0, "max": 19.99, "score": 60.0},
                    {"min": 20.0, "max": 49.99, "score": 100.0},
                ],
            },
            "seller": {
                "candidate_count": [{"min": 1, "max": 1, "score": 25.0}],
                "average_score": [{"min": 80, "max": 84.99, "score": 33.33}],
                "virtual_inventory_share": [{"min": 30, "max": 49.99, "score": 40.0}],
                "feedback_count": [{"min": 2, "max": 9, "score": 40.0}],
            },
        },
    }

    migrated = migrate_discovery_config_payload(payload)

    assert migrated["score_mode"] == "percent"
    assert migrated["bands"]["item"]["price"][0]["score"] == 20.0
    assert migrated["bands"]["item"]["price"][1]["score"] == 60.0
    assert migrated["bands"]["item"]["price"][2]["score"] == 100.0
    assert migrated["bands"]["item"]["wants"][0]["score"] == 33.32
    assert migrated["bands"]["seller"]["candidate_count"][0]["score"] == 25.0
    assert migrated["levels"]["item"]["virtual"]["clear"] == 100.0


def test_discovery_config_repairs_known_broken_all_hundred_price_bands():
    payload = DiscoveryConfig().model_dump(mode="json")
    payload["bands"]["item"]["price"] = [
        {"min": 2.01, "max": 9.99, "score": 100.0},
        {"min": 10.0, "max": 19.99, "score": 100.0},
        {"min": 20.0, "max": 49.99, "score": 100.0},
        {"min": 50.0, "max": 99.99, "score": 100.0},
        {"min": 100.0, "max": None, "score": 100.0},
    ]

    migrated = migrate_discovery_config_payload(payload)

    assert [band["score"] for band in migrated["bands"]["item"]["price"]] == [20.0, 60.0, 100.0, 70.0, 40.0]


def test_discovery_config_includes_crawler_and_rotation_defaults():
    config = DiscoveryConfig()

    assert config.crawler.warmup_homepage is True
    assert config.crawler.anti_detection_enabled is True
    assert config.crawler.risk_guard_enabled is True
    assert config.crawler.use_payload_has_next_page is True
    assert config.rotation.account_enabled is False
    assert config.rotation.proxy_enabled is False
    assert config.rotation.account_state_dir == 'state'
    assert config.ai.max_retries == 3
    assert config.ai.retry_backoff_ms == 800
    assert config.ai.max_consecutive_failures == 8
    assert config.ai.min_attempts_for_failure_rate == 10
    assert config.ai.max_failure_rate_percent == 35
    assert config.ai.allow_summary_repair is True


def test_discovery_config_excludes_removed_hard_filters_section():
    config = DiscoveryConfig()

    payload = config.model_dump(mode="json")

    assert "hard_filters" not in payload
