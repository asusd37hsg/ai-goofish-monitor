import asyncio
import importlib
import os
import sys
import types

from src.domain.models.task import Task
from src.infrastructure.persistence.sqlite_task_repository import SqliteTaskRepository


def _save_tasks(db_path, task_configs):
    repository = SqliteTaskRepository(db_path=str(db_path))
    for index, task_config in enumerate(task_configs):
        asyncio.run(
            repository.save(
                Task(
                    id=index,
                    task_name=task_config["task_name"],
                    enabled=task_config.get("enabled", True),
                    keyword=task_config["keyword"],
                    description=task_config.get("description", ""),
                    analyze_images=task_config.get("analyze_images", True),
                    max_pages=task_config["max_pages"],
                    personal_only=task_config["personal_only"],
                    min_price=task_config.get("min_price"),
                    max_price=task_config.get("max_price"),
                    cron=task_config.get("cron"),
                    ai_prompt_base_file=task_config.get("ai_prompt_base_file", ""),
                    ai_prompt_criteria_file=task_config.get("ai_prompt_criteria_file", ""),
                    account_state_file=task_config.get("account_state_file"),
                    account_strategy=task_config.get("account_strategy", "auto"),
                    free_shipping=task_config.get("free_shipping", True),
                    new_publish_option=task_config.get("new_publish_option"),
                    region=task_config.get("region"),
                    decision_mode=task_config.get("decision_mode", "ai"),
                    keyword_rules=task_config.get("keyword_rules", []),
                    is_running=task_config.get("is_running", False),
                )
            )
        )


def test_cli_runs_single_task_with_prompt(tmp_path, load_json_fixture, monkeypatch):
    fake_scraper = types.ModuleType("src.scraper")

    async def placeholder_scrape(task_config, debug_limit):
        return 0

    fake_scraper.scrape_xianyu = placeholder_scrape
    monkeypatch.setitem(sys.modules, "src.scraper", fake_scraper)
    sys.modules.pop("spider_v2", None)

    spider_v2 = importlib.import_module("spider_v2")
    config_data = load_json_fixture("config.sample.json")

    base_prompt = "Base prompt. " + ("x" * 120) + " {{CRITERIA_SECTION}}"
    criteria_prompt = "Criteria text for A7M4."

    base_path = tmp_path / "base_prompt.txt"
    criteria_path = tmp_path / "criteria_prompt.txt"
    base_path.write_text(base_prompt, encoding="utf-8")
    criteria_path.write_text(criteria_prompt, encoding="utf-8")

    config_data[0]["ai_prompt_base_file"] = str(base_path)
    config_data[0]["ai_prompt_criteria_file"] = str(criteria_path)

    config_data[1]["ai_prompt_base_file"] = str(base_path)
    config_data[1]["ai_prompt_criteria_file"] = str(criteria_path)

    db_path = tmp_path / "app.sqlite3"
    _save_tasks(db_path, config_data)

    state_path = tmp_path / "state.json"
    state_path.write_text("{}", encoding="utf-8")

    monkeypatch.setattr(spider_v2, "STATE_FILE", str(state_path))
    monkeypatch.setenv("APP_DATABASE_FILE", str(db_path))
    monkeypatch.setenv("ACCOUNT_STATE_DIR", str(tmp_path / "missing-state-dir"))

    called = []

    async def fake_scrape_xianyu(task_config, debug_limit):
        called.append(task_config["task_name"])
        assert "{{CRITERIA_SECTION}}" not in task_config["ai_prompt_text"]
        assert "Criteria text for A7M4." in task_config["ai_prompt_text"]
        return 1

    monkeypatch.setattr(spider_v2, "scrape_xianyu", fake_scrape_xianyu)
    monkeypatch.setattr(sys, "argv", ["spider_v2.py", "--task-name", "Sony A7M4"])

    asyncio.run(spider_v2.main())

    assert called == ["Sony A7M4"]


def test_cli_runs_keyword_mode_without_prompt_files(tmp_path, load_json_fixture, monkeypatch):
    fake_scraper = types.ModuleType("src.scraper")

    async def placeholder_scrape(task_config, debug_limit):
        return 0

    fake_scraper.scrape_xianyu = placeholder_scrape
    monkeypatch.setitem(sys.modules, "src.scraper", fake_scraper)
    sys.modules.pop("spider_v2", None)

    spider_v2 = importlib.import_module("spider_v2")
    config_data = load_json_fixture("config.sample.json")
    config_data[0]["enabled"] = True
    config_data[0]["decision_mode"] = "keyword"
    config_data[0]["keyword_rules"] = ["a7m4", "验货宝"]
    config_data[0]["ai_prompt_base_file"] = "missing_base.txt"
    config_data[0]["ai_prompt_criteria_file"] = "missing_criteria.txt"

    db_path = tmp_path / "app.sqlite3"
    _save_tasks(db_path, config_data)

    state_path = tmp_path / "state.json"
    state_path.write_text("{}", encoding="utf-8")
    monkeypatch.setattr(spider_v2, "STATE_FILE", str(state_path))
    monkeypatch.setenv("APP_DATABASE_FILE", str(db_path))
    monkeypatch.setenv("ACCOUNT_STATE_DIR", str(tmp_path / "missing-state-dir"))

    captured = []

    async def fake_scrape_xianyu(task_config, debug_limit):
        captured.append(task_config)
        return 1

    monkeypatch.setattr(spider_v2, "scrape_xianyu", fake_scrape_xianyu)
    monkeypatch.setattr(sys, "argv", ["spider_v2.py", "--task-name", "Sony A7M4"])

    asyncio.run(spider_v2.main())

    assert len(captured) == 1
    assert captured[0]["decision_mode"] == "keyword"
    assert captured[0]["ai_prompt_text"] == ""
