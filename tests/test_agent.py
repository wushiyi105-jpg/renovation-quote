"""Stage C tests: read-only tools, tool-or-final plan, replay and pages."""

from __future__ import annotations

import json

import pytest
from fastapi.testclient import TestClient

from renovation_quote.domain.agent import confirm_agent, run_agent_report
from renovation_quote.domain.engine import TamperError
from renovation_quote.domain.facts import build_facts
from renovation_quote.domain.plan import PlanError
from renovation_quote.domain.store import SheetStore
from renovation_quote.domain.tools import ToolArgumentError, ToolNotFoundError, ToolRegistry
from renovation_quote.iface.web import app
from tests.fixture_model import valid_output

client = TestClient(app)


@pytest.fixture
def sample_facts(sample_case: dict) -> dict:
    return build_facts(sample_case)


def test_seven_tools_and_argument_errors(sample_case: dict, sample_facts: dict) -> None:
    registry = ToolRegistry(sample_facts, sample_case["sources"])
    assert len(registry.describe()) == 7
    assert registry.call("quote_overview", {})["observation"]["quote_id"] == "RQ-3072"
    first = sample_facts["items"][0]["item_id"]
    assert registry.call("line_detail", {"line_id": first})["observation"]["item_id"] == first
    assert registry.call("source_lookup", {"source_id": "S1"})["observation"]["version"]
    with pytest.raises(ToolNotFoundError):
        registry.call("missing", {})
    with pytest.raises(ToolArgumentError):
        registry.call("line_detail", {"item_id": "NOPE"})
    with pytest.raises(ToolArgumentError):
        registry.call("quote_overview", {"x": 1})


def test_plan_requires_two_distinct_tools(sample_case: dict, tmp_path) -> None:
    facts = build_facts(sample_case)
    store = SheetStore(tmp_path / "plans.sqlite3")
    steps = iter(
        [
            {"action": "tool", "tool": "quote_overview", "args": {}, "reason": "总览"},
            {"action": "final", "output": valid_output(facts), "reason": "结论"},
        ]
    )
    with pytest.raises(PlanError):
        run_agent_report(sample_case, decide=lambda state, trace: next(steps), store=store)


def test_agent_run_and_confirm_replay(sample_case: dict, tmp_path) -> None:
    facts = build_facts(sample_case)
    store = SheetStore(tmp_path / "plans.sqlite3")
    first = facts["lines"][0]["line_id"]
    steps = iter(
        [
            {"action": "tool", "tool": "quote_overview", "args": {}, "reason": "总览"},
            {"action": "tool", "tool": "line_detail", "args": {"line_id": first}, "reason": "条目"},
            {"action": "final", "output": valid_output(facts), "reason": "结论"},
        ]
    )
    record = run_agent_report(sample_case, decide=lambda state, trace: next(steps), store=store)
    assert record["status"] == "model_validated"
    assert record["agent_plan"]["summary"]["tools"] == ["quote_overview", "line_detail"]
    assert len(record["plan_sha256"]) == 64
    assert len(record["final_sha256"]) == 64
    assert confirm_agent(record["report_id"], store)["status"] == "confirmed"


def test_confirm_rejects_tampered_observation(sample_case: dict, tmp_path) -> None:
    facts = build_facts(sample_case)
    store = SheetStore(tmp_path / "plans.sqlite3")
    first = facts["lines"][0]["line_id"]
    steps = iter(
        [
            {"action": "tool", "tool": "quote_overview", "args": {}, "reason": "总览"},
            {"action": "tool", "tool": "line_detail", "args": {"line_id": first}, "reason": "条目"},
            {"action": "final", "output": valid_output(facts), "reason": "结论"},
        ]
    )
    record = run_agent_report(sample_case, decide=lambda state, trace: next(steps), store=store)
    plan = record["marks"]["agent_plan"]
    plan["trace"][0]["observation"]["quote_id"] = "LC-9999"
    store.save({**record, "marks": {**record["marks"], "agent_plan": plan}})
    with pytest.raises(TamperError):
        confirm_agent(record["report_id"], store)


def test_agent_http_and_pages(model_env, model_state, sample_case: dict, tmp_path) -> None:
    facts = build_facts(sample_case)
    first = facts["lines"][0]["line_id"]
    model_state.queue = [
        json.dumps(
            {"action": "tool", "tool": "quote_overview", "args": {}, "reason": "总览"},
            ensure_ascii=False,
        ),
        json.dumps(
            {
                "action": "tool",
                "tool": "line_detail",
                "args": {"line_id": first},
                "reason": "条目",
            },
            ensure_ascii=False,
        ),
        json.dumps(
            {"action": "final", "output": valid_output(facts), "reason": "结论"},
            ensure_ascii=False,
        ),
    ]
    response = client.post("/agent/reports", json=sample_case)
    assert response.status_code == 200
    body = response.json()
    assert body["steps"] == 3
    assert body["tools"] == ["quote_overview", "line_detail"]
    for path in ("/", "/workbench", "/intake", "/reports-page", "/agent", "/settings", "/about"):
        assert client.get(path).status_code == 200
    assert client.get(body["page"]).status_code == 200
    assert client.get("/static/app.css").status_code == 200


def test_agent_endpoint_maps_plan_error(model_env, model_state, sample_case: dict) -> None:
    model_state.queue = [
        json.dumps(
            {"action": "final", "output": valid_output(build_facts(sample_case)), "reason": "跳步"},
            ensure_ascii=False,
        )
    ]
    response = client.post("/agent/reports", json=sample_case)
    assert response.status_code == 422
    assert "final before any successful tool call" in response.json()["detail"]
