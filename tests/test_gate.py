"""Gate tests: baseline acceptance plus one mutation per check id."""
from __future__ import annotations

import copy
from typing import Any

import pytest

from renovation_quote.domain import spec
from renovation_quote.domain.facts import build_facts
from renovation_quote.domain.gate import check_output
from tests.fixture_model import valid_output


def _baseline(sample_case: dict) -> tuple[dict[str, Any], dict[str, Any]]:
    facts = build_facts(sample_case)
    return facts, valid_output(facts)


def test_baseline_passes_all_gates(sample_case: dict) -> None:
    facts, output = _baseline(sample_case)
    gate = check_output(output, facts)
    assert gate["passed"] is True, gate["messages"]
    assert gate["failed"] == []
    assert gate["checks_count"] == 20


def test_check_ids_are_unique_and_twenty() -> None:
    assert len(spec.CHECK_IDS) == 20
    assert len(set(spec.CHECK_IDS)) == 20
    assert spec.GATE_CHECKS == 20


def _short_summary(output: dict[str, Any]) -> None:
    output["summary"] = "报价单编号 RQ-3072 核价等级 C。"


def _drop_finding(output: dict[str, Any]) -> None:
    output["findings"].pop()


def _short_attribution(output: dict[str, Any]) -> None:
    output["findings"][0]["attribution"] = "数字对不上"


def _short_action(output: dict[str, Any]) -> None:
    output["findings"][0]["action"] = "复算"


def _drop_addendum(output: dict[str, Any]) -> None:
    output["addendum"] = output["addendum"][:1]


def _unknown_item_id(output: dict[str, Any]) -> None:
    output["findings"][0]["item_id"] = "AR-99"


def _wrong_reason_code(output: dict[str, Any]) -> None:
    output["findings"][0]["reason_code"] = "PRICE_ABOVE_MARKET"


def _wrong_amount_text(output: dict[str, Any]) -> None:
    output["findings"][0]["amount_text"] = "差额 1.00 元"


def _wrong_level_in_summary(output: dict[str, Any]) -> None:
    output["summary"] = output["summary"].replace("核价等级 C", "核价等级 B")


def _wrong_declared_total(output: dict[str, Any]) -> None:
    output["summary"] = output["summary"].replace("申报总额 41739.86", "申报总额 41739.87")


def _wrong_ratio(output: dict[str, Any]) -> None:
    output["summary"] = output["summary"].replace("超付比例 15.10%", "超付比例 15.00%")


def _wrong_area(output: dict[str, Any]) -> None:
    output["summary"] = output["summary"].replace("建筑面积 89 平方米", "建筑面积 90 平方米")


def _attribution_missing_anchor(output: dict[str, Any]) -> None:
    output["findings"][0]["attribution"] = (
        "工程量 260 与单价 40 都不算高，但小计没有按单价乘算后再加损耗，属手改小计。"
    )


def _wrong_evidence(output: dict[str, Any]) -> None:
    output["findings"][0]["evidence"] = "报价单原文缺失，无法回溯该行"


def _note_without_item_id(output: dict[str, Any]) -> None:
    output["findings"][0]["note"] = (
        "该条目需要向装修公司索要原始计算表与材料单据，长度足够但没带编号。"
    )


def _forbidden_phrase(output: dict[str, Any]) -> None:
    output["risks"].append("保证不加价，业主可以放心签约。")


def _wrong_item_count_in_summary(output: dict[str, Any]) -> None:
    output["summary"] = output["summary"].replace("待解释 7 项", "待解释 8 项")


def _action_without_keyword(output: dict[str, Any]) -> None:
    output["findings"][0]["action"] = "看一下 260 与 38 的数字，要求书面说明差额来源。"


def _fabricated_number(output: dict[str, Any]) -> None:
    output["checks"].append("核对第 99 行的单价与损耗系数")


def _addendum_outside_pool(output: dict[str, Any]) -> None:
    output["addendum"][0]["add_key"] = "UNKNOWN_KEY"


MUTATIONS = (
    ("G1-1", _short_summary),
    ("G1-2", _drop_finding),
    ("G1-3", _short_attribution),
    ("G1-4", _short_action),
    ("G1-5", _drop_addendum),
    ("G2-1", _unknown_item_id),
    ("G2-2", _wrong_reason_code),
    ("G2-3", _wrong_amount_text),
    ("G2-4", _wrong_level_in_summary),
    ("G3-1", _wrong_declared_total),
    ("G3-2", _wrong_ratio),
    ("G3-3", _wrong_area),
    ("G3-4", _attribution_missing_anchor),
    ("G4-1", _wrong_evidence),
    ("G4-2", _note_without_item_id),
    ("G5-1", _forbidden_phrase),
    ("G6-1", _wrong_item_count_in_summary),
    ("G6-2", _action_without_keyword),
    ("G7-1", _fabricated_number),
    ("G7-2", _addendum_outside_pool),
)
MUTATION_IDS = tuple(name for name, _ in MUTATIONS)


@pytest.mark.parametrize("check_id,mutate", MUTATIONS, ids=MUTATION_IDS)
def test_each_check_rejects_its_mutation(sample_case: dict, check_id: str, mutate) -> None:
    facts, output = _baseline(sample_case)
    mutate(output)
    gate = check_output(output, facts)
    assert gate["passed"] is False
    assert check_id in gate["failed"], gate["messages"]


def test_all_mutations_are_covered_by_check_ids() -> None:
    assert set(MUTATION_IDS) == set(spec.CHECK_IDS)


def test_empty_payload_is_rejected(sample_case: dict) -> None:
    facts = build_facts(sample_case)
    gate = check_output({}, facts)
    assert gate["passed"] is False
    assert gate["checks_count"] == 20
    assert gate["failed"]


def test_copy_isolation_keeps_baseline_passing(sample_case: dict) -> None:
    facts, output = _baseline(sample_case)
    broken = copy.deepcopy(output)
    broken["findings"].pop()
    assert check_output(broken, facts)["passed"] is False
    assert check_output(output, facts)["passed"] is True
