"""Gate: 20 deterministic checks between the recomputed quote and model output."""
from __future__ import annotations

import re
from typing import Any

from renovation_quote.domain import spec

_NUMBER_RE = re.compile(r"\d+(?:\.\d+)?")


def _length(value: Any) -> int:
    return len(value) if isinstance(value, str) else -1


def _keys_exact(row: Any, keys: tuple[str, ...]) -> bool:
    return isinstance(row, dict) and set(row) == set(keys)


def _text_fields_ok(findings: list[Any], key: str, low: int, high: int) -> bool:
    for row in findings:
        if not isinstance(row, dict):
            return False
        size = _length(row.get(key))
        if size < low or size > high:
            return False
    return True


def _numbers_outside(text: str, allowed: set[str]) -> list[str]:
    values: set[float] = set()
    for token in allowed:
        try:
            values.add(round(float(token), 4))
        except ValueError:
            continue
    bad: list[str] = []
    for token in _NUMBER_RE.findall(text):
        if token in allowed:
            continue
        try:
            value = float(token)
        except ValueError:
            bad.append(token)
            continue
        if round(value, 4) in values:
            continue
        bad.append(token)
    return bad


def _model_text(output: dict[str, Any]) -> str:
    parts: list[str] = []
    if isinstance(output.get("summary"), str):
        parts.append(output["summary"])
    for row in output.get("findings") or []:
        if not isinstance(row, dict):
            continue
        for key in ("attribution", "amount_text", "action", "note"):
            if isinstance(row.get(key), str):
                parts.append(row[key])
    for row in output.get("addendum") or []:
        if not isinstance(row, dict):
            continue
        for key in ("label", "rationale"):
            if isinstance(row.get(key), str):
                parts.append(row[key])
    for key in ("checks", "risks"):
        for row in output.get(key) or []:
            if isinstance(row, str):
                parts.append(row)
    return "\n".join(parts)


def run_gate(facts: dict[str, Any], output: dict[str, Any]) -> tuple[bool, list[str], list[str]]:
    """Return (passed, failed check ids, failure messages)."""
    failed: list[str] = []
    messages: list[str] = []

    def fail(check_id: str, message: str) -> None:
        if check_id not in failed:
            failed.append(check_id)
        messages.append(f"{check_id}: {message}")

    items = {item["item_id"]: item for item in facts["items"]}
    item_ids = list(facts["item_ids"])
    totals = facts["totals"]
    anchors = facts["anchors"]
    counts = facts["counts"]

    summary = output.get("summary")
    if not isinstance(summary, str):
        summary = ""
    findings = output.get("findings")
    if not isinstance(findings, list):
        findings = []
    addendum = output.get("addendum")
    if not isinstance(addendum, list):
        addendum = []
    checks = output.get("checks")
    if not isinstance(checks, list):
        checks = []
    risks = output.get("risks")
    if not isinstance(risks, list):
        risks = []

    low, high = spec.LIMITS["summary"]
    if not low <= len(summary) <= high:
        fail("G1-1", f"summary 长度 {len(summary)} 不在 {low}-{high}")

    if len(findings) != len(item_ids):
        fail("G1-2", f"findings 条数 {len(findings)} != 条目数 {len(item_ids)}")
    else:
        for index, row in enumerate(findings):
            if not _keys_exact(row, spec.FINDING_KEYS):
                fail("G1-2", f"findings[{index}] 字段集不符")
                break
        else:
            seen = [row["item_id"] for row in findings]
            if len(set(seen)) != len(seen):
                fail("G1-2", "findings 的 item_id 重复")
            if seen != item_ids:
                fail("G1-2", "findings 顺序或编号与 item_ids 不一致")

    low, high = spec.LIMITS["attribution"]
    if not _text_fields_ok(findings, "attribution", low, high):
        fail("G1-3", f"attribution 必填且长度 {low}-{high}")

    low, high = spec.LIMITS["action"]
    if not _text_fields_ok(findings, "action", low, high):
        fail("G1-4", f"action 必填且长度 {low}-{high}")

    low, high = spec.ADDENDUM_LIMITS["count"]
    if not low <= len(addendum) <= high:
        fail("G1-5", f"addendum 条数 {len(addendum)} 不在 {low}-{high}")
    else:
        for index, row in enumerate(addendum):
            if not _keys_exact(row, spec.ADDENDUM_KEYS):
                fail("G1-5", f"addendum[{index}] 字段集不符")
                break
            if not isinstance(row["expected_amount"], str):
                fail("G1-5", f"addendum[{index}].expected_amount 必须是字符串")
                break
            label_low, label_high = spec.ADDENDUM_LIMITS["label"]
            if not label_low <= _length(row["label"]) <= label_high:
                fail("G1-5", f"addendum[{index}].label 长度不符")
                break
            note_low, note_high = spec.ADDENDUM_LIMITS["rationale"]
            if not note_low <= _length(row["rationale"]) <= note_high:
                fail("G1-5", f"addendum[{index}].rationale 长度不符")
                break

    note_low, note_high = spec.LIMITS["note"]
    if not _text_fields_ok(findings, "note", note_low, note_high):
        fail("G4-2", f"note 必填且长度 {note_low}-{note_high}")

    seen_ids = {row.get("item_id") for row in findings if isinstance(row, dict)}
    missing = [item_id for item_id in item_ids if item_id not in seen_ids]
    extra = sorted(str(item_id) for item_id in seen_ids - set(item_ids))
    if missing or extra:
        fail("G2-1", f"条目集合不等，缺 {missing}，多 {extra}")

    for row in findings:
        item = items.get(row.get("item_id"))
        if item is None:
            fail("G2-2", f"未知 item_id {row.get('item_id')}")
            break
        if row.get("reason_code") != item["reason_code"]:
            fail("G2-2", f"{item['item_id']} reason_code 应为 {item['reason_code']}")
            break

    for row in findings:
        item = items.get(row.get("item_id"))
        if item is None:
            continue
        if row.get("amount_text") != item["amount_text"]:
            fail("G2-3", f"{item['item_id']} amount_text 未照抄：{row.get('amount_text')}")
            break

    if f"报价单编号 {anchors['quote_id']}" not in summary:
        fail("G2-4", "summary 缺「报价单编号」")
    if f"核价等级 {facts['level']}" not in summary:
        fail("G2-4", "summary 缺「核价等级」")

    if f"申报总额 {totals['declared_text']} 元" not in summary:
        fail("G3-1", "summary 缺「申报总额」或数字不符")
    if f"应报总额 {totals['expected_text']} 元" not in summary:
        fail("G3-1", "summary 缺「应报总额」或数字不符")

    if f"超付 {totals['overpay_text']} 元" not in summary:
        fail("G3-2", "summary 缺「超付」金额或数字不符")
    if f"超付比例 {totals['ratio_text']}%" not in summary:
        fail("G3-2", "summary 缺「超付比例」或数字不符")

    if f"建筑面积 {anchors['area_text']} 平方米" not in summary:
        fail("G3-3", "summary 缺「建筑面积」或数字不符")
    if f"损耗上限 {anchors['loss_cap_text']}" not in summary:
        fail("G3-3", "summary 缺「损耗上限」")

    for row in findings:
        item = items.get(row.get("item_id"))
        if item is None:
            continue
        text = row.get("attribution")
        if not isinstance(text, str) or any(
            f"{anchor}" not in text for anchor in item["anchors"]
        ):
            fail("G3-4", f"{item['item_id']} attribution 未带齐锚点数字 {item['anchors']}")
            break

    for row in findings:
        item = items.get(row.get("item_id"))
        if item is None:
            continue
        evidence = row.get("evidence")
        if evidence != item["evidence"]:
            fail("G4-1", f"{item['item_id']} evidence 未照抄原文片段")
            break
        if item["evidence"] not in facts["trace_text"]:
            fail("G4-1", f"{item['item_id']} evidence 无法回溯到报价原文")
            break

    for row in findings:
        if not isinstance(row.get("note"), str) or not isinstance(row.get("item_id"), str):
            continue
        if row["item_id"] not in row["note"]:
            fail("G4-2", f"{row['item_id']} note 未带 item_id")
            break

    text = _model_text(output)
    for phrase in spec.FORBIDDEN_PHRASES:
        if phrase in text:
            fail("G5-1", f"出现禁用话术「{phrase}」")
            break

    if f"待解释 {counts['items']} 项" not in summary:
        fail("G6-1", "summary 缺「待解释 N 项」或数字不符")
    if f"阻断 {counts['blocking']} 条" not in summary:
        fail("G6-1", "summary 缺「阻断 B 条」或数字不符")

    for row in findings:
        action = row.get("action")
        if not isinstance(action, str):
            fail("G6-2", "action 必须是字符串")
            break
        if not any(word in action for word in spec.CHECK_ACTIONS):
            fail("G6-2", f"{row.get('item_id')} action 缺核对动作词")
            break
        if not any(char.isdigit() for char in action):
            fail("G6-2", f"{row.get('item_id')} action 缺数字")
            break

    bad_numbers = _numbers_outside(text, set(facts["allowed_numbers"]))
    if bad_numbers:
        fail("G7-1", f"出现程序未给出的数字：{sorted(set(bad_numbers))[:5]}")

    candidates = {row["add_key"]: row for row in facts["addendum_candidates"]}
    addendum_low, addendum_high = spec.ADDENDUM_LIMITS["count"]
    if addendum_low <= len(addendum) <= addendum_high:
        for row in addendum:
            if not isinstance(row, dict):
                continue
            key = row.get("add_key")
            if key not in candidates:
                fail("G7-2", f"addendum 出现候选池外的 add_key {key}")
                break
            if row.get("expected_amount") != candidates[key]["expected_text"]:
                fail("G7-2", f"{key} expected_amount 未照抄候选金额")
                break

    return not failed, failed, messages


def check_output(output: dict[str, Any], facts: dict[str, Any]) -> dict[str, Any]:
    """Gate result envelope used by the engine, CLI and web layer."""
    passed, failed, messages = run_gate(facts, output)
    return {
        "passed": passed,
        "failed": failed,
        "messages": messages,
        "checks_count": spec.GATE_CHECKS,
    }
