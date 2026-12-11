"""Deterministic, gate-passing model output derived from program facts."""
from __future__ import annotations

from typing import Any

ATTR = {
    "ARITH": (
        "工程量 {q} 与单价 {p} 都不算高，但小计没有按单价乘算后再加损耗，"
        "常见于报价员手改小计或沿用上一版数字。"
    ),
    "PRICE": (
        "单价 {p} 元已高于同档指导价上限，工程量 {q} 又按整面积计，"
        "报价方常用品牌升级解释，但规格参数并未同步变更。"
    ),
    "LOSS": (
        "损耗率按施工面积 {q} 与单价 {p} 元计，超出上限的部分没有工艺依据，"
        "属于把材料浪费计入业主账上。"
    ),
    "MISSING": (
        "合同清单要求按 {q} 平方米计，参照单价 {p} 元，但报价单整项缺失，"
        "常见于把必做项留到施工中追加。"
    ),
    "DUP": (
        "同一分项已按 {q} 平方米、{p} 元计价，又以二次追加名义重复出现，"
        "属于把同一段工程量拆成两笔收费。"
    ),
}

ACTION = {
    "ARITH": "复算 {line} 的 {q} 与 {p} 两个数字，要求按原单价重开小计并书面说明差额来源。",
    "PRICE": "比价 {p} 元与同档指导价上限，要求按上限重报或书面给出品牌与工艺差异清单。",
    "LOSS": "核对损耗依据，要求按上限重算 {q} 平方米的材料用量并提供领料单。",
    "MISSING": "索要{label}施工面积 {q} 平方米与单价依据，要求在下版报价单中单列后再谈总价。",
    "DUP": "核对 {line} 与主行 {q} 平方米工程量，要求合并为一行计价并退回重复部分。",
}

RATIONALE = {
    "WATERPROOF": "合同清单必做项，报价单未列，需在下版按实际防水面积单列并写明闭水试验责任。",
    "SITE_PROTECTION": (
        "施工期覆盖门窗、地面与成品的常规支出，报价单未列，建议要求单列并写明保护标准。"
    ),
    "WASTE_REMOVAL": "拆改垃圾外运与消纳费用，报价单未列，建议按实际车次或按项单列并写明消纳地点。",
}


def _summary(facts: dict[str, Any]) -> str:
    totals = facts["totals"]
    anchors = facts["anchors"]
    counts = facts["counts"]
    return (
        f"报价单编号 {anchors['quote_id']} 已按指导价逐行复算："
        f"申报总额 {totals['declared_text']} 元，按指导价上限与损耗上限重算的应报总额 "
        f"{totals['expected_text']} 元，超付 {totals['overpay_text']} 元，"
        f"超付比例 {totals['ratio_text']}%；建筑面积 {anchors['area_text']} 平方米，"
        f"损耗上限 {anchors['loss_cap_text']}。共裁出待解释 {counts['items']} 项差异，"
        f"其中阻断 {counts['blocking']} 条、提醒 {counts['reminders']} 条，"
        f"核价等级 {facts['level']} 为{facts['verdict']}，"
        "建议先要求装修公司逐条书面说明，再按下版报价单谈价，核对单本身不作结算依据。"
    )


def valid_output(facts: dict[str, Any]) -> dict[str, Any]:
    findings: list[dict[str, Any]] = []
    for item in facts["items"]:
        quantity, price = item["anchors"]
        kind = item["kind"]
        findings.append(
            {
                "item_id": item["item_id"],
                "reason_code": item["reason_code"],
                "attribution": ATTR[kind].format(q=quantity, p=price),
                "amount_text": item["amount_text"],
                "action": ACTION[kind].format(
                    q=quantity, p=price, line=item["line_id"], label=item["label"]
                ),
                "evidence": item["evidence"],
                "note": (
                    f"{item['item_id']} 的判断以报价单原文与指导价区间为准，"
                    "需向装修公司索要该行原始计算表与材料单据。"
                ),
            }
        )

    addendum = [
        {
            "add_key": row["add_key"],
            "label": row["label"],
            "expected_amount": row["expected_text"],
            "rationale": RATIONALE.get(
                row["add_key"],
                "报价单未列该项，建议要求装修公司在下版报价中单列并写明计价口径。",
            ),
        }
        for row in facts["addendum_candidates"]
    ]

    checks = [
        "核对报价单全部六行的小计、损耗系数与单价区间",
        f"复算申报总额 {facts['totals']['declared_text']} 元与应报总额 "
        f"{facts['totals']['expected_text']} 元的差额构成",
        "索要防水与成品保护两项的施工面积、单价依据与材料单据",
    ]
    risks = [
        "指导价为区间参照，实际成交受品牌与工艺影响，核对单不构成结算依据。",
        "漏项与重复计价需装修公司书面确认，口头承诺与口头报价不作为凭证。",
        "损耗上限按常规工艺设定，特殊工艺需另行约定并在合同中写明。",
    ]
    return {
        "summary": _summary(facts),
        "findings": findings,
        "addendum": addendum,
        "checks": checks,
        "risks": risks,
    }
