"""Markdown rendering: nine sections of the owner-side quote check sheet."""
from __future__ import annotations

from typing import Any

from renovation_quote.domain import spec


def _money(value: float) -> str:
    return f"{value:.2f}"


def _pct(value: float) -> str:
    return f"{value:.0%}"


def _provenance(meta: dict[str, Any] | None) -> list[str]:
    if not meta:
        return []
    lines = ["## 0. 版本与来源", ""]
    lines.append(f"- 阶段：{meta.get('stage', 'unknown')}")
    lines.append(f"- 是否人工编辑：{'是' if meta.get('edited') else '否'}")
    for label, key in (
        ("原模型稿", "original_output_sha256"),
        ("模型稿", "model_output_sha256"),
        ("计划", "plan_sha256"),
        ("成稿", "final_sha256"),
    ):
        value = meta.get(key)
        if value:
            lines.append(f"- {label}摘要：`{value}`")
    lines.append("")
    log = meta.get("edit_log") or []
    if log:
        lines.extend(["### 人工编辑记录", ""])
        for index, item in enumerate(log, start=1):
            fields = "/".join(item.get("fields", []))
            lines.append(
                f"- 第 {index} 次（{item.get('at', '')}）：{fields}；"
                f"前稿 `{item.get('before_sha256', '')[:16]}` → "
                f"后稿 `{item.get('after_sha256', '')[:16]}`"
            )
        lines.append("")
    return lines


def render_markdown(
    case: dict[str, Any],
    facts: dict[str, Any],
    output: dict[str, Any],
    meta: dict[str, Any] | None = None,
) -> str:
    meta = meta or {}
    quote = facts["quote"]
    totals = facts["totals"]
    anchors = facts["anchors"]
    counts = facts["counts"]
    items = {item["item_id"]: item for item in facts["items"]}
    lines: list[str] = []
    add = lines.append

    add(f"# 报价差异与补项核对单 · {quote['quote_id']}")
    add("")
    add(f"- 报告编号：`{case.get('report_id', '未分配')}`")
    add(
        f"- 案例：`{case.get('case_id', '')}`　版本：{meta.get('version', 1)}　"
        f"报价日：{facts['as_of']}"
    )
    add(f"- 口径：{spec.DIFFERENCE}；金额、损耗、等级均由程序复算，模型只做归因与建议")
    add("")
    lines.extend(_provenance(meta))

    add("## 1. 核价结论")
    add("")
    add(
        f"申报总额 {totals['declared_text']} 元，按指导价上限与损耗上限重算的应报总额 "
        f"{totals['expected_text']} 元，超付 {totals['overpay_text']} 元"
        f"（超付比例 {totals['ratio_text']}%）。"
    )
    add("")
    add(
        f"共裁出 {counts['items']} 条待解释差异（阻断 {counts['blocking']} 条、"
        f"提醒 {counts['reminders']} 条），核价等级 **{facts['level']} · {facts['verdict']}**。"
    )
    add("")
    add(f"> {output['summary']}")
    add("")
    add(
        "> 条目金额口径互不相同（超价按市场价差、重复按整行重算），**不可直接相加**，"
        f"汇总口径以超付金额 {totals['overpay_text']} 元为准。"
    )
    add("")

    add("## 2. 报价单与指导价来源")
    add("")
    add("| 项 | 内容 |")
    add("| --- | --- |")
    add(f"| 报价单 | {quote['quote_id']}（{quote['vendor']}） |")
    add(f"| 项目地址 | {quote['district']}，建筑面积 {anchors['area_text']} 平方米 |")
    add(f"| 承包方式 | {quote['contract_type']} |")
    add(f"| 指导价 | {facts['reference']['name']}，版本 {facts['reference']['version']} |")
    add(f"| 指导价时点 | {facts['reference']['as_of']} |")
    add(f"| 损耗上限 | {anchors['loss_cap_text']}（超出部分按上限重算） |")
    add(f"| 报价行数 | {counts['lines']} 行 |")
    add("")
    add("| 分项 | 单位 | 区间下限 | 区间上限 | 来源 |")
    add("| --- | --- | --- | --- | --- |")
    for row in facts["reference"]["prices"]:
        add(
            f"| {row['label']} | {row['unit']} | {_money(row['low'])} | "
            f"{_money(row['high'])} | {row['source']} |"
        )
    add("")

    add("## 3. 逐行复算")
    add("")
    add("| 行号 | 分项 | 工程量 | 单价 | 损耗 | 复算金额 | 申报金额 | 差额 |")
    add("| --- | --- | --- | --- | --- | --- | --- | --- |")
    for line in facts["lines"]:
        add(
            f"| {line['line_id']} | {line['label']} | {line['quantity']:g} | "
            f"{_money(line['unit_price'])} | {_pct(line['loss_rate'])} | "
            f"{_money(line['calc'])} | {_money(line['declared_amount'])} | "
            f"{_money(line['diff'])} |"
        )
    add("")
    add(
        "复算金额 = 工程量 × 单价 ×（1+损耗率），允许 0.01 元舍入误差；"
        "差额 = 申报金额 − 复算金额。"
    )
    add("")

    add("## 4. 差异条目清单")
    add("")
    add("| 编号 | 类型 | 严重度 | 金额口径 | 复算说明 | 规则 |")
    add("| --- | --- | --- | --- | --- | --- |")
    for item in facts["items"]:
        severity = "阻断" if item["blocking"] else "提醒"
        add(
            f"| {item['item_id']} | {item['kind_label']} | {severity} | "
            f"{item['amount_text']} | {item['detail']} | {item['rule']} |"
        )
    add("")
    add("| 规则号 | 规则 | 处置 |")
    add("| --- | --- | --- |")
    for rule_id, text, action in spec.RULES:
        add(f"| {rule_id} | {text} | {action} |")
    add("")

    add("## 5. 语义归因与核对动作")
    add("")
    for row in output["findings"]:
        item = items.get(row["item_id"])
        label = item["kind_label"] if item else "未知条目"
        add(f"### {row['item_id']} · {label}")
        add("")
        add(f"- 归因：{row['attribution']}")
        add(f"- 动作：{row['action']}")
        add(f"- 金额口径：{row['amount_text']}（责任说明见 note）")
        add(f"- 原文：{row['evidence']}")
        add(f"- 说明：{row['note']}")
        add("")

    add("## 6. 应补报价项")
    add("")
    candidates = {row["add_key"]: row for row in facts["addendum_candidates"]}
    add("| 补项 | 名称 | 估算金额 | 依据 |")
    add("| --- | --- | --- | --- |")
    for row in output["addendum"]:
        basis = candidates.get(row["add_key"], {}).get("basis", "")
        add(f"| {row['add_key']} | {row['label']} | {row['expected_amount']} | {basis} |")
    add("")
    for row in output["addendum"]:
        add(f"- {row['label']}：{row['rationale']}")
    add("")

    add("## 7. 风险提示与门禁")
    add("")
    add("**发布前核对动作**")
    add("")
    for line in output["checks"]:
        add(f"- {line}")
    add("")
    add("**业主风险提示**")
    add("")
    for line in output["risks"]:
        add(f"- {line}")
    add("")
    add("**20 项门禁**")
    add("")
    add("| 检查 | 结果 |")
    add("| --- | --- |")
    failed = set(meta.get("gate_failed") or [])
    for check_id in spec.CHECK_IDS:
        add(f"| {check_id} | {'未通过' if check_id in failed else '通过'} |")
    add("")
    add(
        f"门禁合计 {meta.get('gate_checks', spec.GATE_CHECKS)} 项，"
        f"{'全部通过' if meta.get('gate_passed') else '存在未通过项'}；"
        f"模型请求次数 {meta.get('model_requests', 0)} 次。"
    )
    add("")

    add("## 8. 来源与摘要")
    add("")
    add(
        f"- 案例：`{case.get('case_id', '')}`；报告：`{case.get('report_id', '')}`；"
        f"版本 {meta.get('version', 1)}"
    )
    add(f"- 输入摘要：`{meta.get('input_sha256') or case.get('input_sha256', '')}`")
    add(f"- 报价单：{quote['quote_id']}（{quote['vendor']}，{quote['district']}）")
    add(f"- 指导价：{facts['reference']['name']}（{facts['reference']['version']}）")
    for source in case.get("sources") or []:
        add(f"- 来源：{source['name']}（{source['version']}）")
    add(
        f"- 程序摘要：申报 {totals['declared_text']} 元 / 应报 {totals['expected_text']} 元 / "
        f"超付 {totals['overpay_text']} 元（{totals['ratio_text']}%）/ "
        f"条目 {counts['items']} 条（阻断 {counts['blocking']}）/ 等级 {facts['level']}"
    )
    add("")
    add(
        "> 本核对单为业主侧复核工具产物，金额与等级不构成结算依据；"
        "签约前须与装修公司逐条书面确认。"
    )
    add("")
    return "\n".join(lines)