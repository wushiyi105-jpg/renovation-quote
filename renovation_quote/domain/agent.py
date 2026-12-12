"""Runtime tool loop and plan replay for renovation-quote."""

from __future__ import annotations

import hashlib
import json
from typing import Any

from renovation_quote.domain.engine import GateFailure, ReportNotFound, TamperError
from renovation_quote.domain.facts import build_facts
from renovation_quote.domain.gate import check_output
from renovation_quote.domain.model import (
    HttpTransport,
    ModelConfig,
    build_messages,
    parse_envelope,
)
from renovation_quote.domain.plan import (
    PlanError,
    explain_trace,
    plan_summary,
    replay_tools,
)
from renovation_quote.domain.plan import (
    run_agent_plan as run_tool_plan,
)
from renovation_quote.domain.render import render_markdown
from renovation_quote.domain.store import SheetStore
from renovation_quote.domain.tools import TOOL_STEP_LIMIT


def _digest(payload: Any) -> str:
    text = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _report_id(input_sha: str, version: int, output: dict[str, Any]) -> str:
    return "RQ-" + _digest({"input": input_sha, "version": version, "output": output})[:12].upper()


def _assemble(
    case: dict[str, Any],
    facts: dict[str, Any],
    output: dict[str, Any],
    gate: dict[str, Any],
    plan: dict[str, Any],
) -> dict[str, Any]:
    from renovation_quote.domain.engine import canonical_digest

    input_sha = canonical_digest(case)
    report_id = _report_id(input_sha, 1, output)
    meta = {
        **case,
        "report_id": report_id,
        "version": 1,
        "gate_checks": gate["checks_count"],
        "gate_passed": gate["passed"],
        "model_requests": plan["http_requests"],
        "input_sha256": input_sha,
    }
    markdown = render_markdown(facts, output, meta)
    marks = dict(gate)
    marks["agent_plan"] = plan
    record = {
        "report_id": report_id,
        "case_id": case["case_id"],
        "title": case["title"],
        "sources": case["sources"],
        "input_sha256": input_sha,
        "version": 1,
        "status": "model_validated",
        "item_count": facts["counts"]["items"],
        "blocking": facts["counts"]["blocking"],
        "payload": output,
        "marks": marks,
        "markdown": markdown,
        "edits": [],
        "facts": facts,
        "proof": hashlib.sha256(markdown.encode("utf-8")).hexdigest(),
    }
    record["agent_plan"] = plan
    record["plan_sha256"] = _digest(plan)
    record["final_sha256"] = _digest(
        {
            "input": input_sha,
            "output": output,
            "gate": {"passed": gate["passed"], "failed": gate["failed"]},
            "plan": plan,
        }
    )
    marks["plan_sha256"] = record["plan_sha256"]
    marks["final_sha256"] = record["final_sha256"]
    return record


def run_agent_report(
    case: dict[str, Any],
    decide: Any = None,
    transport: Any = None,
    store: SheetStore | None = None,
    config: ModelConfig | None = None,
) -> dict[str, Any]:
    facts = build_facts(case)
    store = store or SheetStore()
    source_refs = [
        {"name": item["name"].strip(), "version": item["version"].strip()}
        for item in case["sources"]
    ]
    if decide is None:
        if transport is None:
            config = config or ModelConfig.from_env()
            transport = HttpTransport(config)

        def decide(state: dict[str, Any], trace: list[dict[str, Any]]) -> dict[str, Any]:
            instruction = (
                "你可以调用只读工具读取核价差异条目、报价明细、指导价、合同范围与来源，"
                "然后一次性给出最终报价差异与补项核对单。"
                "每步只输出一个 JSON 对象：\n"
                '调用工具时：{"action":"tool","tool":"工具名","args":{...},"reason":"为什么查"}\n'
                '给出终稿时：{"action":"final","output":{summary,findings,addendum,'
                'checks,risks},"reason":"结论"}\n'
                f"可用工具：{json.dumps(state['tools'], ensure_ascii=False)}\n"
                f"已执行步骤：{json.dumps(trace, ensure_ascii=False, default=str)}\n"
                f"当前是第 {state['step']} 步，最多 {TOOL_STEP_LIMIT} 步。"
                "至少先调用两个不同工具读取证据，再给终稿；终稿必须通过全部确定性门禁。"
            )
            envelope = transport.post(
                build_messages(facts) + [{"role": "user", "content": instruction}]
            )
            return _parse_decision(parse_envelope(envelope))

    output, trace = run_tool_plan(facts, source_refs, decide)
    gate = check_output(output, facts)
    plan = {
        "tool_version": "1.0",
        "step_limit": TOOL_STEP_LIMIT,
        "trace": trace,
        "summary": plan_summary(trace),
        "explain": explain_trace(trace),
        "http_requests": getattr(transport, "requests_made", 0),
    }
    record = _assemble(case, facts, output, gate, plan)
    store.save(record)
    if not gate["passed"]:
        raise GateFailure(gate, record)
    _write_agent_evidence(record, gate, plan)
    return record


def _parse_decision(content: str) -> dict[str, Any]:
    text = content.strip()
    if text.startswith("```"):
        lines = text.splitlines()
        if len(lines) >= 3 and lines[-1].strip().startswith("```"):
            text = "\n".join(lines[1:-1])
    try:
        data = json.loads(text)
    except json.JSONDecodeError as exc:
        raise PlanError("model decision is not a JSON object") from exc
    if not isinstance(data, dict):
        raise PlanError("model decision must be a JSON object")
    return data


def _write_agent_evidence(
    record: dict[str, Any], gate: dict[str, Any], plan: dict[str, Any]
) -> None:
    import os
    from pathlib import Path

    target = os.environ.get("RENOVATION_QUOTE_AGENT_EVIDENCE", "").strip()
    if not target:
        return
    payload = {
        "synthetic": True,
        "review_id": record["report_id"],
        "status": record["status"],
        "gate_passed": gate["passed"],
        "gate_checks": gate["checks_count"],
        "gate_failed": gate["failed"],
        "tools": plan["summary"]["tools"],
        "tool_calls": plan["summary"]["tool_calls"],
        "step_count": plan["summary"]["step_count"],
        "plan_sha256": record["plan_sha256"],
        "final_sha256": record["final_sha256"],
        "input_sha256": record["input_sha256"],
        "trace_sha256": _digest(plan["trace"]),
        "summary_length": len(record["payload"]["summary"]),
        "findings_count": len(record["payload"]["findings"]),
    }
    Path(target).parent.mkdir(parents=True, exist_ok=True)
    body = json.dumps(payload, ensure_ascii=False, indent=2) + "\n"
    Path(target).write_text(body, encoding="utf-8")


def confirm_agent(report_id: str, store: SheetStore | None = None) -> dict[str, Any]:
    store = store or SheetStore()
    row = store.get(report_id)
    if row is None:
        raise ReportNotFound(report_id)
    actual = hashlib.sha256(row["markdown"].encode("utf-8")).hexdigest()
    if actual != row["proof"]:
        raise TamperError(f"{report_id} markdown changed after generation")
    plan = (row.get("marks") or {}).get("agent_plan") or {}
    if plan.get("trace"):
        try:
            replay_tools(row["facts"], row["sources"], plan["trace"])
        except PlanError as exc:
            raise TamperError(f"{report_id} tool observations changed: {exc}") from exc
    check = check_output(row["payload"], row["facts"])
    if not check["passed"]:
        raise TamperError(f"{report_id} payload no longer passes gates: {check['failed']}")
    if row["status"] == "confirmed":
        return row
    marks = dict(check)
    if plan:
        marks["agent_plan"] = plan
        for key in ("plan_sha256", "final_sha256"):
            if key in (row.get("marks") or {}):
                marks[key] = row["marks"][key]
    record = {**row, "status": "confirmed", "marks": marks, "proof": actual}
    store.save(record)
    return store.get(report_id) or record
