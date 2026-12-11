"""Norms and constants shared by the renovation-quote domain layers."""
from __future__ import annotations

ARTIFACT_KIND = "报价差异与补项核对单"
MODEL_TASK = "对核价差异做语义归因并提出应补报价项"
DIFFERENCE = "业主侧核价，非公司侧报价"

ITEM_KINDS = ("ARITH", "PRICE", "LOSS", "MISSING", "DUP")
KIND_LABELS = {
    "ARITH": "算术不符",
    "PRICE": "单价超区间",
    "LOSS": "损耗超上限",
    "MISSING": "漏项",
    "DUP": "重复计价",
}
KIND_PREFIX = {"ARITH": "AR", "PRICE": "PR", "LOSS": "LS", "MISSING": "MS", "DUP": "DP"}

REASON_CODES = {
    "ARITH": "AMOUNT_MISMATCH",
    "PRICE": "PRICE_ABOVE_MARKET",
    "LOSS": "LOSS_OVER_CAP",
    "MISSING": "SCOPE_MISSING",
    "DUP": "DUPLICATE_CHARGE",
}
REASON_LABELS = {
    "AMOUNT_MISMATCH": "小计复算不一致",
    "PRICE_ABOVE_MARKET": "单价高于指导价区间",
    "LOSS_OVER_CAP": "损耗率高于分类上限",
    "SCOPE_MISSING": "合同必做项未单列",
    "DUPLICATE_CHARGE": "同一分项重复计价",
}

ARITH_TOLERANCE = 0.01
PRICE_BLOCK_RATIO = 0.30
LOSS_CAP = 0.10

RULES = (
    ("R-AR-01", "申报小计必须等于 工程量 × 单价 ×（1+损耗率），允许 0.01 元舍入误差", "阻断"),
    ("R-PR-01", "单价不得超过指导价区间上限；超出上限 30% 以上按异常报价处理", "提醒/阻断"),
    ("R-LS-01", f"损耗率不得超过上限 {LOSS_CAP:.0%}，超出部分按上限重算", "提醒"),
    ("R-MS-01", "合同清单内的必做项必须在报价单中单列，未列即为漏项", "阻断"),
    ("R-DP-01", "同一分项不得以「追加」「二次」等名义重复计价", "阻断"),
)

LEVELS = {"A": "可直接确认", "B": "议价后签署", "C": "要求重报"}
VERDICT_LABELS = LEVELS

CHECK_IDS = (
    "G1-1",
    "G1-2",
    "G1-3",
    "G1-4",
    "G1-5",
    "G2-1",
    "G2-2",
    "G2-3",
    "G2-4",
    "G3-1",
    "G3-2",
    "G3-3",
    "G3-4",
    "G4-1",
    "G4-2",
    "G5-1",
    "G6-1",
    "G6-2",
    "G7-1",
    "G7-2",
)
GATE_CHECKS = len(CHECK_IDS)

OUTPUT_KEYS = ("summary", "findings", "addendum", "checks", "risks")
FINDING_KEYS = (
    "item_id",
    "reason_code",
    "attribution",
    "amount_text",
    "action",
    "evidence",
    "note",
)
ADDENDUM_KEYS = ("add_key", "label", "expected_amount", "rationale")

CHECK_ACTIONS = ("核对", "复核", "复算", "比价", "议价", "索要")

FORBIDDEN_PHRASES = (
    "绝对放心",
    "保证不加价",
    "最低价",
    "包过",
    "免单",
    "内部价",
    "无条件退款",
    "100%",
    "稳赚",
    "零风险",
)

LIMITS = {
    "summary": (150, 450),
    "attribution": (20, 100),
    "action": (10, 120),
    "note": (20, 100),
    "evidence": (6, 80),
    "amount_text": (5, 40),
}
ADDENDUM_LIMITS = {"count": (2, 5), "label": (4, 40), "rationale": (30, 120)}
CHECKS_LIMITS = {"count": (2, 4), "item": (15, 80)}
RISKS_LIMITS = {"count": (2, 3), "item": (20, 100)}

SCHEMA_VERSION = "0.2"
