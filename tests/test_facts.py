"""Facts-layer tests: recomputation, item cutting and level mapping."""
from __future__ import annotations

import pytest

from renovation_quote.domain import spec
from renovation_quote.domain.facts import FactsError, build_facts


def test_sample_counts(sample_case: dict) -> None:
    facts = build_facts(sample_case)
    counts = facts["counts"]
    assert counts["lines"] == 6
    assert counts["items"] == 7
    assert counts["blocking"] == 4
    assert counts["reminders"] == 3
    assert counts["arith"] == 1
    assert counts["price"] == 3
    assert counts["loss"] == 1
    assert counts["missing"] == 1
    assert counts["dup"] == 1
    assert counts["rules"] == len(spec.RULES)


def test_totals_use_market_cap_and_loss_cap(sample_case: dict) -> None:
    facts = build_facts(sample_case)
    totals = facts["totals"]
    assert totals["declared_total"] == 41739.86
    assert totals["expected_total"] == 35435.86
    assert totals["overpay"] == 6304.0
    assert totals["overpay_text"] == "6304.00"
    assert totals["ratio_text"] == "15.10"


def test_item_ids_follow_kind_order(sample_case: dict) -> None:
    facts = build_facts(sample_case)
    assert facts["item_ids"] == ["AR-01", "PR-01", "PR-02", "PR-03", "LS-01", "MS-01", "DP-01"]


def test_arith_item_uses_declared_minus_recalc(sample_case: dict) -> None:
    facts = build_facts(sample_case)
    item = next(row for row in facts["items"] if row["kind"] == "ARITH")
    assert item["amount"] == 582.4
    assert item["blocking"] is True
    assert "11065.60" in item["detail"]
    assert item["evidence"] in facts["trace_text"]


def test_price_items_split_by_block_ratio(sample_case: dict) -> None:
    facts = build_facts(sample_case)
    price = [row for row in facts["items"] if row["kind"] == "PRICE"]
    assert [row["blocking"] for row in price] == [False, True, False]
    assert price[1]["amount"] == 1728.0
    assert price[2]["amount"] == 1560.0


def test_loss_item_charges_only_excess(sample_case: dict) -> None:
    facts = build_facts(sample_case)
    item = next(row for row in facts["items"] if row["kind"] == "LOSS")
    assert item["amount"] == 197.6
    assert item["blocking"] is False
    assert "12%" in item["detail"]


def test_missing_item_uses_reference_estimate(sample_case: dict) -> None:
    facts = build_facts(sample_case)
    item = next(row for row in facts["items"] if row["kind"] == "MISSING")
    assert item["label"] == "卫生间防水"
    assert item["amount"] == 630.0
    assert item["blocking"] is True
    assert item["evidence"] in facts["trace_text"]


def test_duplicate_line_is_flagged_and_excluded_from_expected(sample_case: dict) -> None:
    facts = build_facts(sample_case)
    assert facts["lines"][5]["duplicate"] is True
    assert facts["lines"][3]["duplicate"] is False
    item = next(row for row in facts["items"] if row["kind"] == "DUP")
    assert item["amount"] == 1722.0
    assert item["blocking"] is True


def test_level_is_c_for_four_blocking(sample_case: dict) -> None:
    facts = build_facts(sample_case)
    assert facts["level"] == "C"
    assert facts["verdict"] == "要求重报"


def test_level_b_for_two_blocking(sample_case: dict) -> None:
    case = sample_case
    facts_in = case["facts"]
    facts_in["quote"]["lines"] = facts_in["quote"]["lines"][:2]
    facts_in["quote"]["lines"][1]["loss_rate"] = 0.06
    facts_in["reference"]["required_scope"] = []
    facts = build_facts(case)
    assert facts["counts"]["blocking"] == 1
    assert facts["level"] == "B"


def test_level_a_without_blocking(sample_case: dict) -> None:
    case = sample_case
    facts_in = case["facts"]
    facts_in["quote"]["lines"] = [facts_in["quote"]["lines"][1]]
    facts_in["reference"]["required_scope"] = []
    facts = build_facts(case)
    assert facts["counts"]["items"] == 0
    assert facts["level"] == "A"
    assert facts["verdict"] == "可直接确认"


def test_addendum_candidates_cover_scope_and_optional(sample_case: dict) -> None:
    facts = build_facts(sample_case)
    keys = [row["add_key"] for row in facts["addendum_candidates"]]
    assert keys == ["WATERPROOF", "SITE_PROTECTION", "WASTE_REMOVAL"]
    assert [row["expected_text"] for row in facts["addendum_candidates"]] == [
        "630.00",
        "800.00",
        "1200.00",
    ]


def test_anchors_and_allowed_numbers(sample_case: dict) -> None:
    facts = build_facts(sample_case)
    assert facts["anchors"]["quote_id"] == "RQ-3072"
    assert facts["anchors"]["area_text"] == "89"
    assert facts["anchors"]["loss_cap_text"] == "10%"
    assert "41739.86" in facts["allowed_numbers"]
    assert "6304.00" in facts["allowed_numbers"]


def _drop_quote(case: dict) -> None:
    case["facts"].pop("quote")


def _empty_lines(case: dict) -> None:
    case["facts"]["quote"]["lines"] = []


def _negative_quantity(case: dict) -> None:
    case["facts"]["quote"]["lines"][0]["quantity"] = -1


def _zero_price(case: dict) -> None:
    case["facts"]["quote"]["lines"][0]["unit_price"] = 0


def _loss_above_one(case: dict) -> None:
    case["facts"]["quote"]["lines"][0]["loss_rate"] = 1.5


def _unknown_item_key(case: dict) -> None:
    case["facts"]["quote"]["lines"][0]["item_key"] = "UNKNOWN"


def _string_amount(case: dict) -> None:
    case["facts"]["quote"]["lines"][0]["declared_amount"] = "11648"


def _empty_price_table(case: dict) -> None:
    case["facts"]["reference"]["prices"] = []


@pytest.mark.parametrize(
    "mutate",
    [
        _drop_quote,
        _empty_lines,
        _negative_quantity,
        _zero_price,
        _loss_above_one,
        _unknown_item_key,
        _string_amount,
        _empty_price_table,
    ],
)
def test_invalid_facts_raise(sample_case: dict, mutate) -> None:
    mutate(sample_case)
    with pytest.raises(FactsError):
        build_facts(sample_case)
