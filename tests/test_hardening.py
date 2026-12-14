"""Trust-boundary hardening tests for renovation-quote."""
from __future__ import annotations

import copy
import json

import pytest
from fastapi.testclient import TestClient
from typer.testing import CliRunner

from renovation_quote.domain.agent import run_agent_report
from renovation_quote.domain.engine import (
    ConfirmedVersionError,
    EditsRejected,
    TamperError,
    apply_edits,
    confirm_report,
    run_report,
)
from renovation_quote.domain.facts import build_facts
from renovation_quote.domain.store import SheetStore
from renovation_quote.iface.cli import app as cli_app
from renovation_quote.iface.web import app as web_app
from tests.fixture_model import valid_output

runner = CliRunner()
client = TestClient(web_app)


def _base_record(model_env, model_state, sample_case, tmp_path):
    output = valid_output(build_facts(sample_case))
    model_state.content = json.dumps(output, ensure_ascii=False)
    record, gate = run_report(sample_case, store=SheetStore(tmp_path / "base.sqlite3"))
    assert gate["passed"] is True
    return record


def _agent_steps(facts, output):
    first = facts["items"][0]["item_id"]
    return iter(
        [
            {"action": "tool", "tool": "quote_overview", "args": {}, "reason": "总览"},
            {"action": "tool", "tool": "quote_detail", "args": {}, "reason": "报价明细"},
            {
                "action": "tool",
                "tool": "item_detail",
                "args": {"item_id": first},
                "reason": "核对条目",
            },
            {"action": "final", "output": output, "reason": "成稿"},
        ]
    )


def _agent_record(sample_case, tmp_path):
    facts = build_facts(sample_case)
    output = valid_output(facts)
    store = SheetStore(tmp_path / "agent.sqlite3")
    steps = _agent_steps(facts, output)
    record = run_agent_report(
        sample_case,
        decide=lambda state, trace: next(steps),
        store=store,
    )
    return record, store


def test_confirm_rebuilds_full_facts_and_case(model_env, model_state, sample_case, tmp_path):
    record = _base_record(model_env, model_state, sample_case, tmp_path)
    row = SheetStore(tmp_path / "base.sqlite3").get(record["report_id"])
    row["facts"] = copy.deepcopy(row["facts"])
    row["facts"]["counts"]["items"] = 999
    SheetStore(tmp_path / "base.sqlite3").save(row)
    with pytest.raises(TamperError):
        confirm_report(record["report_id"], SheetStore(tmp_path / "base.sqlite3"))


def test_confirm_rejects_payload_changed_without_markdown(
    model_env, model_state, sample_case, tmp_path
):
    record = _base_record(model_env, model_state, sample_case, tmp_path)
    store = SheetStore(tmp_path / "base.sqlite3")
    row = store.get(record["report_id"])
    row["payload"]["summary"] = row["payload"]["summary"] + " 额外"
    store.save(row)
    with pytest.raises(TamperError):
        confirm_report(record["report_id"], store)


def test_confirm_rejects_agent_final_output_tamper(sample_case, tmp_path):
    record, store = _agent_record(sample_case, tmp_path)
    row = store.get(record["report_id"])
    row["plan"]["trace"][-1]["output"]["summary"] += " 篡改"
    store.save(row)
    with pytest.raises(TamperError):
        confirm_report(record["report_id"], store)


def test_confirm_rejects_missing_agent_plan(sample_case, tmp_path):
    record, store = _agent_record(sample_case, tmp_path)
    row = store.get(record["report_id"])
    row["plan"] = None
    store.save(row)
    with pytest.raises(TamperError):
        confirm_report(record["report_id"], store)


def test_base_record_has_no_agent_plan(model_env, model_state, sample_case, tmp_path):
    record = _base_record(model_env, model_state, sample_case, tmp_path)
    store = SheetStore(tmp_path / "base.sqlite3")
    row = store.get(record["report_id"])
    assert row["stage"] == "base"
    assert row["plan"] is None
    assert "agent_plan" not in row["marks"]
    assert confirm_report(record["report_id"], store)["status"] == "confirmed"


def test_legal_edit_preserves_plan_and_provenance(sample_case, tmp_path):
    record, store = _agent_record(sample_case, tmp_path)
    original = store.get(record["report_id"])
    new_summary = original["payload"]["summary"] + " 复核时保持同一事实与来源。"
    edited = apply_edits(record["report_id"], {"summary": new_summary}, store=store)
    assert edited["version"] == 2
    assert edited["edited"] is True
    assert edited["plan"] == original["plan"]
    assert edited["original_output"] == original["original_output"]
    assert edited["edit_log"][0]["before"]["summary"] == original["payload"]["summary"]
    assert edited["edit_log"][0]["after"]["summary"] == new_summary
    assert confirm_report(edited["report_id"], store)["status"] == "confirmed"


def test_confirmed_record_cannot_be_edited(sample_case, tmp_path):
    record, store = _agent_record(sample_case, tmp_path)
    confirmed = confirm_report(record["report_id"], store)
    with pytest.raises(ConfirmedVersionError):
        apply_edits(confirmed["report_id"], {"summary": confirmed["payload"]["summary"]}, store)


def test_unknown_edit_key_is_rejected(sample_case, tmp_path):
    record, store = _agent_record(sample_case, tmp_path)
    with pytest.raises(EditsRejected):
        apply_edits(record["report_id"], {"magic": 1}, store=store)


def test_web_and_cli_confirm_share_full_verifier(
    model_env, model_state, sample_case, tmp_path, monkeypatch
):
    record = _base_record(model_env, model_state, sample_case, tmp_path)
    db = tmp_path / "base.sqlite3"
    monkeypatch.setenv("RENOVATION_QUOTE_DB", str(db))
    model_env["RENOVATION_QUOTE_DB"] = str(db)
    store = SheetStore(db)
    row = store.get(record["report_id"])
    row["markdown"] = row["markdown"] + " 篡改"
    store.save(row)
    response = client.post(f"/reports/{record['report_id']}/confirm")
    assert response.status_code == 409
    result = runner.invoke(cli_app, ["confirm", "-r", record["report_id"]], env=model_env)
    assert result.exit_code == 5


def test_edit_log_is_replayed(sample_case, tmp_path):
    record, store = _agent_record(sample_case, tmp_path)
    edited = apply_edits(
        record["report_id"],
        {"summary": record["payload"]["summary"] + " 复核时保持同一事实与来源。"},
        store=store,
    )
    row = store.get(edited["report_id"])
    row["edit_log"][0]["after"]["summary"] = row["edit_log"][0]["before"]["summary"]
    store.save(row)
    with pytest.raises(TamperError):
        confirm_report(edited["report_id"], store)


def test_agent_plan_rejects_changed_tool_observation(sample_case, tmp_path):
    record, store = _agent_record(sample_case, tmp_path)
    row = store.get(record["report_id"])
    row["plan"]["trace"][0]["observation"]["quote_id"] = "RQ-9999"
    store.save(row)
    with pytest.raises(TamperError):
        confirm_report(record["report_id"], store)


def test_agent_plan_rejects_missing_final(sample_case, tmp_path):
    record, store = _agent_record(sample_case, tmp_path)
    row = store.get(record["report_id"])
    row["plan"]["trace"].pop()
    store.save(row)
    with pytest.raises(TamperError):
        confirm_report(record["report_id"], store)