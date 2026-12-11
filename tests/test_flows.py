"""End-to-end flow tests over the synthetic HTTP model server."""
from __future__ import annotations

import json
import sqlite3
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from typer.testing import CliRunner

from renovation_quote.domain import engine
from renovation_quote.domain.facts import build_facts
from renovation_quote.domain.model import (
    ModelConfigError,
    ModelHTTPError,
    ModelOutputError,
    ModelTimeout,
)
from renovation_quote.domain.store import SheetStore
from renovation_quote.iface.cli import app as cli_app
from renovation_quote.iface.web import app as web_app
from tests.fixture_model import valid_output

ROOT = Path(__file__).resolve().parents[1]
SAMPLE = ROOT / "examples" / "renovation-quote-case.json"
runner = CliRunner()


def _payload(sample_case: dict) -> str:
    facts = build_facts(sample_case)
    return json.dumps(valid_output(facts), ensure_ascii=False)


def _store(tmp_path: Path) -> SheetStore:
    return SheetStore(tmp_path / "flow.sqlite3")


def test_build_draft_is_model_pending(sample_case: dict) -> None:
    draft = engine.build_draft(sample_case)
    assert draft["status"] == "model_pending"
    assert draft["artifact_kind"] == "报价差异与补项核对单"
    assert len(draft["input_sha256"]) == 64


def test_run_report_persists_validated(model_env, model_state, sample_case: dict, tmp_path) -> None:
    model_state.content = _payload(sample_case)
    store = _store(tmp_path)
    record, gate = engine.run_report(sample_case, store=store)
    assert gate["passed"] is True
    assert gate["checks_count"] == 20
    assert record["status"] == "model_validated"
    assert record["item_count"] == 7
    assert record["blocking"] == 4
    assert record["report_id"].startswith("RQ-")
    stored = store.get(record["report_id"])
    assert stored is not None
    assert stored["proof"] == record["proof"]
    assert "报价差异与补项核对单" in stored["markdown"]


def test_run_report_without_model_config(monkeypatch, sample_case: dict, tmp_path) -> None:
    for key in (
        "RENOVATION_QUOTE_MODEL_BASE_URL",
        "RENOVATION_QUOTE_MODEL_API_KEY",
        "RENOVATION_QUOTE_MODEL_NAME",
    ):
        monkeypatch.delenv(key, raising=False)
    with pytest.raises(ModelConfigError):
        engine.run_report(sample_case, store=_store(tmp_path))


def test_run_report_http_error(model_env, model_state, sample_case: dict, tmp_path) -> None:
    model_state.status = 500
    model_state.content = "boom"
    with pytest.raises(ModelHTTPError):
        engine.run_report(sample_case, store=_store(tmp_path))


def test_run_report_timeout(model_env, model_state, sample_case: dict, tmp_path, monkeypatch):
    monkeypatch.setenv("RENOVATION_QUOTE_MODEL_TIMEOUT", "0.2")
    model_state.delay = 1.0
    with pytest.raises(ModelTimeout):
        engine.run_report(sample_case, store=_store(tmp_path))


def test_run_report_bad_output(model_env, model_state, sample_case: dict, tmp_path) -> None:
    model_state.content = "这不是 JSON"
    with pytest.raises(ModelOutputError):
        engine.run_report(sample_case, store=_store(tmp_path))


def test_gate_failure_keeps_record(model_env, model_state, sample_case: dict, tmp_path) -> None:
    facts = build_facts(sample_case)
    output = valid_output(facts)
    output["summary"] = "太短了"
    model_state.content = json.dumps(output, ensure_ascii=False)
    store = _store(tmp_path)
    with pytest.raises(engine.GateFailure) as excinfo:
        engine.run_report(sample_case, store=store)
    assert "G1-1" in excinfo.value.gate["failed"]
    row = store.get(excinfo.value.record["report_id"])
    assert row is not None
    assert row["status"] == "gate_failed"


def test_edits_create_new_version(model_env, model_state, sample_case: dict, tmp_path) -> None:
    model_state.content = _payload(sample_case)
    store = _store(tmp_path)
    record, _ = engine.run_report(sample_case, store=store)
    edited = engine.apply_edits(
        record["report_id"],
        {"risks": ["指导价为区间参照，实际成交受品牌影响，核对单不构成结算依据。"]},
        store=store,
    )
    assert edited["version"] == 2
    assert edited["report_id"] != record["report_id"]
    assert edited["status"] == "edited"
    assert len(edited["edits"]) == 1


def test_edits_reject_unknown_key(model_env, model_state, sample_case: dict, tmp_path) -> None:
    model_state.content = _payload(sample_case)
    store = _store(tmp_path)
    record, _ = engine.run_report(sample_case, store=store)
    with pytest.raises(engine.EditsRejected):
        engine.apply_edits(record["report_id"], {"price": 1}, store=store)


def test_edits_reject_confirmed_version(
    model_env, model_state, sample_case: dict, tmp_path
) -> None:
    model_state.content = _payload(sample_case)
    store = _store(tmp_path)
    record, _ = engine.run_report(sample_case, store=store)
    engine.confirm_report(record["report_id"], store=store)
    with pytest.raises(engine.ConfirmedVersionError):
        engine.apply_edits(record["report_id"], {"risks": ["调整风险提示"]}, store=store)


def test_confirm_is_idempotent(model_env, model_state, sample_case: dict, tmp_path) -> None:
    model_state.content = _payload(sample_case)
    store = _store(tmp_path)
    record, _ = engine.run_report(sample_case, store=store)
    first = engine.confirm_report(record["report_id"], store=store)
    second = engine.confirm_report(record["report_id"], store=store)
    assert first["status"] == "confirmed"
    assert second["status"] == "confirmed"


def test_confirm_detects_tampering(model_env, model_state, sample_case: dict, tmp_path) -> None:
    model_state.content = _payload(sample_case)
    store = _store(tmp_path)
    record, _ = engine.run_report(sample_case, store=store)
    conn = sqlite3.connect(store.path)
    conn.execute(
        "UPDATE sheets SET markdown = markdown || '篡改' WHERE report_id = ?",
        (record["report_id"],),
    )
    conn.commit()
    conn.close()
    with pytest.raises(engine.TamperError):
        engine.confirm_report(record["report_id"], store=store)


def test_evidence_written_when_requested(
    model_env, model_state, sample_case: dict, tmp_path, monkeypatch
) -> None:
    model_state.content = _payload(sample_case)
    target = tmp_path / "evidence" / "synthetic.json"
    monkeypatch.setenv("RENOVATION_QUOTE_SYNTHETIC_EVIDENCE", str(target))
    record, _ = engine.run_report(sample_case, store=_store(tmp_path))
    assert target.exists()
    payload = json.loads(target.read_text(encoding="utf-8"))
    assert payload["gate_checks"] == 20
    assert payload["counts"]["items"] == 7
    assert payload["report_id"] == record["report_id"]
    assert payload["http_requests"] == 1


def test_cli_run_and_history(model_env, model_state, sample_case: dict) -> None:
    model_state.content = _payload(sample_case)
    result = runner.invoke(cli_app, ["run", "--input", str(SAMPLE)])
    assert result.exit_code == 0, result.output
    assert "门禁 20 项全部通过" in result.output
    history = runner.invoke(cli_app, ["history"])
    assert history.exit_code == 0
    assert "RQ-" in history.output


def test_cli_intake_and_invalid_input(tmp_path: Path) -> None:
    out = tmp_path / "draft.json"
    result = runner.invoke(cli_app, ["intake", "--input", str(SAMPLE), "--out", str(out)])
    assert result.exit_code == 0, result.output
    assert json.loads(out.read_text(encoding="utf-8"))["status"] == "model_pending"
    bad = tmp_path / "bad.json"
    bad.write_text('{"case_id": "x"}', encoding="utf-8")
    broken = runner.invoke(cli_app, ["intake", "--input", str(bad), "--out", str(out)])
    assert broken.exit_code == 2


def test_web_endpoints(model_env, model_state, sample_case: dict) -> None:
    model_state.content = _payload(sample_case)
    client = TestClient(web_app)
    assert client.get("/").status_code == 200
    assert client.get("/healthz").status_code == 200
    sample = client.post("/sample")
    assert sample.status_code == 200, sample.text
    report_id = sample.json()["report_id"]
    assert client.get("/reports").status_code == 200
    page = client.get(f"/reports/{report_id}/page")
    assert page.status_code == 200
    assert "报价差异与补项核对单" in page.text
    sheet = client.get(f"/reports/{report_id}/sheet")
    assert sheet.status_code == 200
    assert "## 5. 语义归因与核对动作" in sheet.text
    assert client.get("/reports/RQ-NOPE/page").status_code == 404


def test_web_confirm_and_edits(model_env, model_state, sample_case: dict) -> None:
    model_state.content = _payload(sample_case)
    client = TestClient(web_app)
    report_id = client.post("/sample").json()["report_id"]
    edited = client.post(
        f"/reports/{report_id}/edits",
        json={"risks": ["指导价为区间参照，核对单不构成结算依据。"]},
    )
    assert edited.status_code == 200, edited.text
    new_id = edited.json()["report_id"]
    confirmed = client.post(f"/reports/{new_id}/confirm")
    assert confirmed.status_code == 200
    assert confirmed.json()["status"] == "confirmed"
    conflict = client.post(f"/reports/{new_id}/edits", json={"risks": ["再改"]})
    assert conflict.status_code == 409
