import json
import shutil
import uuid
from pathlib import Path

from extensions.discovery.config import DiscoveryConfig, load_discovery_config, save_discovery_config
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
            weights={"item": {"wants": 28}, "seller": {"candidate_count": 45}},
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
    assert defaulted.weights.item.wants == 34
    assert defaulted.weights.seller.average_score == 30
    assert defaulted.levels.item.virtual.clear == 23
    assert defaulted.bands.item.price[2].score == 7
    assert defaulted.bands.item.views[0].score == 6.4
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
    assert loaded.weights.item.copyable == 20
    assert loaded.levels.item.copyable.partial == 10
    assert loaded.bands.item.views[-1].score == 16
    assert loaded.bands.seller.feedback_count[-1].score == 10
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

    assert loaded.weights.item.wants == 34
    assert loaded.weights.item.virtual == 23
    assert loaded.weights.item.copyable == 20
    assert loaded.weights.item.demand == 16
    assert loaded.weights.item.price == 7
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
    assert config.ai.max_failure_rate_percent == 35
    assert config.ai.allow_summary_repair is True


def test_discovery_config_excludes_removed_hard_filters_section():
    config = DiscoveryConfig()

    payload = config.model_dump(mode="json")

    assert "hard_filters" not in payload
