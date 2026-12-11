"""Deterministic quote recomputation for renovation_quote.

Every number a reviewer might quote is computed here: line recalculations,
market-capped totals, difference items and their amounts. The model may only
explain and prioritise these items, never rewrite them.
"""
from __future__ import annotations

import re
from typing import Any

from renovation_quote.domain import spec

_NUMBER_RE = re.compile(r"\d+(?:\.\d+)?")


class FactsError(ValueError):
    """Raised when the quote facts are missing, inconsistent or unusable."""


def _num(value: Any, field: str, low: float | None = None, high: float | None = None) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise FactsError(f"{field} 必须是数字")
    number = float(value)
    if low is not None and number < low:
        raise FactsError(f"{field} 不能小于 {low}")
    if high is not None and number > high:
        raise FactsError(f"{field} 不能大于 {high}")
    return number


def _text(value: Any, field: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise FactsError(f"{field} 必须是非空字符串")
    return value.strip()


def _fmt(value: float) -> str:
    return f"{value:.2f}"


def _scale(value: float) -> str:
    text = f"{value:.4f}".rstrip("0").rstrip(".")
    return text


def _price_table(reference: dict[str, Any]) -> dict[str, dict[str, Any]]:
    rows = reference.get("prices")
    if not isinstance(rows, list) or not rows:
        raise FactsError("reference.prices 不能为空")
    table: dict[str, dict[str, Any]] = {}
    for index, row in enumerate(rows):
        if not isinstance(row, dict):
            raise FactsError(f"prices[{index}] 必须是对象")
        key = _text(row.get("item_key"), f"prices[{index}].item_key")
        low = _num(row.get("low"), f"prices[{index}].low", 0)
        high = _num(row.get("high"), f"prices[{index}].high", low)
        table[key] = {
            "item_key": key,
            "label": _text(row.get("label"), f"prices[{index}].label"),
            "unit": _text(row.get("unit"), f"prices[{index}].unit"),
            "low": low,
            "high": high,
            "source": _text(row.get("source"), f"prices[{index}].source"),
        }
    return table


def _scope(
    rows: Any,
    field: str,
    table: dict[str, dict[str, Any]],
    labels: dict[str, str],
) -> list[dict[str, Any]]:
    if rows is None:
        return []
    if not isinstance(rows, list):
        raise FactsError(f"{field} 必须是数组")
    out: list[dict[str, Any]] = []
    for index, row in enumerate(rows):
        if not isinstance(row, dict):
            raise FactsError(f"{field}[{index}] 必须是对象")
        key = _text(row.get("item_key"), f"{field}[{index}].item_key")
        quantity = _num(row.get("est_quantity"), f"{field}[{index}].est_quantity", 0)
        if quantity <= 0:
            raise FactsError(f"{field}[{index}].est_quantity 必须大于 0")
        price = _num(row.get("est_unit_price"), f"{field}[{index}].est_unit_price", 0)
        if price <= 0:
            raise FactsError(f"{field}[{index}].est_unit_price 必须大于 0")
        label = _text(row.get("label"), f"{field}[{index}].label")
        labels[key] = label
        out.append(
            {
                "item_key": key,
                "label": label,
                "unit": _text(row.get("unit"), f"{field}[{index}].unit"),
                "est_quantity": quantity,
                "est_unit_price": price,
                "expected": round(quantity * price, 2),
                "reference": table.get(key, {}).get("label", ""),
                "note": _text(row.get("note"), f"{field}[{index}].note"),
            }
        )
    return out


def _lines(quote: dict[str, Any], table: dict[str, dict[str, Any]]) -> list[dict[str, Any]]:
    rows = quote.get("lines")
    if not isinstance(rows, list) or not rows:
        raise FactsError("quote.lines 不能为空")
    seen: dict[str, int] = {}
    out: list[dict[str, Any]] = []
    for index, row in enumerate(rows):
        if not isinstance(row, dict):
            raise FactsError(f"lines[{index}] 必须是对象")
        line_id = _text(row.get("line_id"), f"lines[{index}].line_id")
        key = _text(row.get("item_key"), f"lines[{index}].item_key")
        if key not in table:
            raise FactsError(f"lines[{index}].item_key={key} 不在指导价表内")
        quantity = _num(row.get("quantity"), f"lines[{index}].quantity", 0)
        if quantity <= 0:
            raise FactsError(f"lines[{index}].quantity 必须大于 0")
        price = _num(row.get("unit_price"), f"lines[{index}].unit_price", 0)
        if price <= 0:
            raise FactsError(f"lines[{index}].unit_price 必须大于 0")
        loss = _num(row.get("loss_rate"), f"lines[{index}].loss_rate", 0, 1)
        declared = _num(row.get("declared_amount"), f"lines[{index}].declared_amount", 0)
        reference = table[key]
        calc = round(quantity * price * (1 + loss), 2)
        capped_price = min(price, reference["high"])
        capped_loss = min(loss, spec.LOSS_CAP)
        recalc = round(quantity * capped_price * (1 + capped_loss), 2)
        duplicate = seen.get(key, 0) > 0
        seen[key] = seen.get(key, 0) + 1
        out.append(
            {
                "line_id": line_id,
                "item_key": key,
                "label": _text(row.get("label"), f"lines[{index}].label"),
                "spec": _text(row.get("spec"), f"lines[{index}].spec"),
                "unit": _text(row.get("unit"), f"lines[{index}].unit"),
                "quantity": quantity,
                "unit_price": price,
                "loss_rate": loss,
                "declared_amount": declared,
                "calc": calc,
                "recalc": recalc,
                "diff": round(declared - calc, 2),
                "duplicate": duplicate,
                "reference": reference,
                "raw_text": _text(row.get("raw_text"), f"lines[{index}].raw_text"),
            }
        )
    return out


def _item_id(kind: str, counters: dict[str, int]) -> str:
    counters[kind] = counters.get(kind, 0) + 1
    return f"{spec.KIND_PREFIX[kind]}-{counters[kind]:02d}"


def _items(
    lines: list[dict[str, Any]],
    missing: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    buckets: dict[str, list[dict[str, Any]]] = {kind: [] for kind in spec.ITEM_KINDS}
    for line in lines:
        reference = line["reference"]
        unit_price = line["unit_price"]
        loss = line["loss_rate"]
        quantity = line["quantity"]
        capped_loss = min(loss, spec.LOSS_CAP)
        if abs(line["diff"]) > spec.ARITH_TOLERANCE:
            buckets["ARITH"].append(
                {
                    "kind": "ARITH",
                    "line_id": line["line_id"],
                    "label": line["label"],
                    "amount": abs(line["diff"]),
                    "amount_text": f"差额 {abs(line['diff']):.2f} 元",
                    "detail": (
                        f"申报 {line['declared_amount']:.2f} 元，按 "
                        f"{_scale(quantity)} × {_scale(unit_price)} × "
                        f"（1+{loss:.0%}）复算为 {line['calc']:.2f} 元"
                    ),
                    "evidence": line["raw_text"],
                    "anchors": [_scale(quantity), _scale(unit_price)],
                    "blocking": True,
                    "rule": "R-AR-01",
                }
            )
        if unit_price > reference["high"]:
            over = unit_price / reference["high"] - 1
            amount = round((unit_price - reference["high"]) * quantity * (1 + capped_loss), 2)
            buckets["PRICE"].append(
                {
                    "kind": "PRICE",
                    "line_id": line["line_id"],
                    "label": line["label"],
                    "amount": amount,
                    "amount_text": f"超价 {amount:.2f} 元",
                    "detail": (
                        f"单价 {_scale(unit_price)} 元 高于指导价上限 "
                        f"{_scale(reference['high'])} 元（超 {over:.2%}）"
                    ),
                    "evidence": line["raw_text"],
                    "anchors": [_scale(quantity), _scale(unit_price)],
                    "blocking": over > spec.PRICE_BLOCK_RATIO,
                    "rule": "R-PR-01",
                }
            )
        if loss > spec.LOSS_CAP + 1e-9:
            amount = round(quantity * unit_price * (loss - spec.LOSS_CAP), 2)
            buckets["LOSS"].append(
                {
                    "kind": "LOSS",
                    "line_id": line["line_id"],
                    "label": line["label"],
                    "amount": amount,
                    "amount_text": f"超损耗 {amount:.2f} 元",
                    "detail": (
                        f"损耗率 {loss:.0%} 超过上限 {spec.LOSS_CAP:.0%}，"
                        f"超出部分按 {quantity * unit_price:.2f} 元 × "
                        f"{loss - spec.LOSS_CAP:.0%} 计"
                    ),
                    "evidence": line["raw_text"],
                    "anchors": [_scale(quantity), _scale(unit_price)],
                    "blocking": False,
                    "rule": "R-LS-01",
                }
            )
        if line["duplicate"]:
            buckets["DUP"].append(
                {
                    "kind": "DUP",
                    "line_id": line["line_id"],
                    "label": line["label"],
                    "amount": line["recalc"],
                    "amount_text": f"重复 {line['recalc']:.2f} 元",
                    "detail": (
                        f"分项 {line['item_key']} 已在报价单中计价，本行以追加名义"
                        f"再次出现，按上限重算 {line['recalc']:.2f} 元"
                    ),
                    "evidence": line["raw_text"],
                    "anchors": [_scale(quantity), _scale(unit_price)],
                    "blocking": True,
                    "rule": "R-DP-01",
                }
            )
    for row in missing:
        buckets["MISSING"].append(
            {
                "kind": "MISSING",
                "line_id": "—",
                "label": row["label"],
                "amount": row["expected"],
                "amount_text": f"缺项估算 {row['expected']:.2f} 元",
                "detail": (
                    f"合同清单要求 {_scale(row['est_quantity'])} {row['unit']}，"
                    f"按参照单价 {_scale(row['est_unit_price'])} 元估算 "
                    f"{row['expected']:.2f} 元，报价单未列此项"
                ),
                "evidence": row["note"],
                "anchors": [_scale(row["est_quantity"]), _scale(row["est_unit_price"])],
                "blocking": True,
                "rule": "R-MS-01",
            }
        )
    items: list[dict[str, Any]] = []
    counters: dict[str, int] = {}
    for kind in spec.ITEM_KINDS:
        for bucket in buckets[kind]:
            bucket["item_id"] = _item_id(kind, counters)
            bucket["kind_label"] = spec.KIND_LABELS[kind]
            bucket["reason_code"] = spec.REASON_CODES[kind]
            items.append(bucket)
    return items


def _level(blocking: int) -> str:
    if blocking == 0:
        return "A"
    if blocking <= 2:
        return "B"
    return "C"


def build_facts(case: dict[str, Any]) -> dict[str, Any]:
    """Recompute the quote and return every hard fact the report needs."""
    facts_in = case.get("facts")
    if not isinstance(facts_in, dict):
        raise FactsError("facts 必须是对象")
    quote = facts_in.get("quote")
    if not isinstance(quote, dict):
        raise FactsError("facts.quote 必须是对象")
    reference = facts_in.get("reference")
    if not isinstance(reference, dict):
        raise FactsError("facts.reference 必须是对象")
    table = _price_table(reference)
    labels: dict[str, str] = {row["item_key"]: row["label"] for row in table.values()}
    lines = _lines(quote, table)
    required = _scope(reference.get("required_scope"), "required_scope", table, labels)
    optional = _scope(reference.get("optional_scope"), "optional_scope", table, labels)
    present = {line["item_key"] for line in lines}
    missing = [row for row in required if row["item_key"] not in present]
    items = _items(lines, missing)

    declared_total = round(sum(line["declared_amount"] for line in lines), 2)
    live_lines = [line for line in lines if not line["duplicate"]]
    expected_total = round(
        sum(line["recalc"] for line in live_lines) + sum(row["expected"] for row in missing),
        2,
    )
    overpay = round(declared_total - expected_total, 2)
    ratio = round(overpay / declared_total * 100, 2) if declared_total else 0.0
    blocking = sum(1 for item in items if item["blocking"])
    level = _level(blocking)

    candidates = [
        {
            "add_key": row["item_key"],
            "label": row["label"],
            "expected_amount": row["expected"],
            "expected_text": _fmt(row["expected"]),
            "basis": f"合同必做项漏项，按 {row['unit']} 参照价估算",
        }
        for row in missing
    ]
    candidates += [
        {
            "add_key": row["item_key"],
            "label": row["label"],
            "expected_amount": row["expected"],
            "expected_text": _fmt(row["expected"]),
            "basis": "业主侧常见漏项，建议要求单列报价",
        }
        for row in optional
    ]

    trace_parts = [line["raw_text"] for line in lines]
    trace_parts += [row["note"] for row in required + optional]
    trace_text = "\n".join(trace_parts)

    facts: dict[str, Any] = {
        "as_of": _text(facts_in.get("as_of"), "facts.as_of"),
        "quote": {
            "quote_id": _text(quote.get("quote_id"), "quote.quote_id"),
            "vendor": _text(quote.get("vendor"), "quote.vendor"),
            "district": _text(quote.get("district"), "quote.district"),
            "area_sqm": _num(quote.get("area_sqm"), "quote.area_sqm", 0),
            "contract_type": _text(quote.get("contract_type"), "quote.contract_type"),
            "lines": lines,
        },
        "reference": {
            "name": _text(reference.get("name"), "reference.name"),
            "version": _text(reference.get("version"), "reference.version"),
            "as_of": _text(reference.get("as_of"), "reference.as_of"),
            "prices": list(table.values()),
            "required_scope": required,
            "optional_scope": optional,
        },
        "trace_text": trace_text,
        "lines": lines,
        "items": items,
        "item_ids": [item["item_id"] for item in items],
        "level": level,
        "verdict": spec.VERDICT_LABELS[level],
        "totals": {
            "declared_total": declared_total,
            "declared_text": _fmt(declared_total),
            "expected_total": expected_total,
            "expected_text": _fmt(expected_total),
            "overpay": overpay,
            "overpay_text": _fmt(overpay),
            "overpay_ratio": ratio,
            "ratio_text": _fmt(ratio),
            "item_amount_sum": round(sum(item["amount"] for item in items), 2),
        },
        "anchors": {
            "quote_id": quote["quote_id"],
            "area_text": _scale(_num(quote.get("area_sqm"), "quote.area_sqm", 0)),
            "loss_cap_text": f"{spec.LOSS_CAP:.0%}",
            "line_count": len(lines),
        },
        "addendum_candidates": candidates,
        "counts": {
            "lines": len(lines),
            "items": len(items),
            "blocking": blocking,
            "reminders": len(items) - blocking,
            "arith": sum(1 for item in items if item["kind"] == "ARITH"),
            "price": sum(1 for item in items if item["kind"] == "PRICE"),
            "loss": sum(1 for item in items if item["kind"] == "LOSS"),
            "missing": sum(1 for item in items if item["kind"] == "MISSING"),
            "dup": sum(1 for item in items if item["kind"] == "DUP"),
            "rules": len(spec.RULES),
        },
    }
    facts["allowed_numbers"] = sorted(_collect_numbers(facts))
    return facts


def _collect_numbers(facts: dict[str, Any]) -> set[str]:
    """Every numeric token the model is allowed to quote."""
    import json

    payload = {key: value for key, value in facts.items() if key != "allowed_numbers"}
    text = json.dumps(payload, ensure_ascii=False)
    tokens = set(_NUMBER_RE.findall(text))
    values = set(tokens)
    for token in list(tokens):
        try:
            value = float(token)
        except ValueError:  # pragma: no cover - regex guarantees floats
            continue
        values.add(_fmt(value))
        values.add(f"{value:.0f}")
        values.add(_scale(value))
    return values
