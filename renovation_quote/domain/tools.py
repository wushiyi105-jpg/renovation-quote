"""Read-only evidence tools for renovation-quote."""

from __future__ import annotations

import hashlib
import json
from collections.abc import Callable
from typing import Any

TOOL_VERSION = "1.0"
TOOL_STEP_LIMIT = 5


class ToolError(ValueError):
    """Unknown tool, bad arguments or unavailable object."""


class ToolNotFoundError(ToolError):
    """The requested tool is not registered."""


class ToolArgumentError(ToolError):
    """Arguments do not match the tool contract."""


def _sha(value: Any) -> str:
    payload = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def _str(args: dict[str, Any], key: str) -> str:
    value = args.get(key)
    if not isinstance(value, str) or not value.strip():
        raise ToolArgumentError(f"argument {key} must be a non-empty string")
    return value.strip()


def _only(args: dict[str, Any], keys: tuple[str, ...]) -> None:
    extra = [key for key in args if key not in keys]
    if extra:
        raise ToolArgumentError(f"unexpected arguments: {sorted(extra)}")


class ToolRegistry:
    """Deterministic read-only view over the recomputed quote."""

    def __init__(self, facts: dict[str, Any], source_refs: list[dict[str, Any]]) -> None:
        self.facts = facts
        self.source_refs = source_refs
        self._lines = {row["line_id"]: row for row in facts["lines"]}
        self._items = {row["item_id"]: row for row in facts["items"]}
        self._prices = {row["item_key"]: row for row in facts["reference"]["prices"]}
        self._tools: dict[str, tuple[str, Callable[[dict[str, Any]], dict[str, Any]]]] = {
            "quote_overview": (
                "总览：报价单、总额、超付、等级、结论与条目编号",
                self._overview,
            ),
            "quote_detail": ("读取报价单头与全部明细行", self._quote_detail),
            "line_detail": ("按行号读取工程量、单价、损耗、申报与复算", self._line_detail),
            "item_detail": ("按条目编号读取归因码、金额、证据与规则", self._item_detail),
            "reference_detail": ("按分项键读取指导价区间与来源", self._reference_detail),
            "scope_detail": ("读取合同必做项与可选补项估算", self._scope_detail),
            "source_lookup": ("按 S 序号读取来源名称与版本", self._source_lookup),
        }

    def describe(self) -> list[dict[str, Any]]:
        return [
            {"name": name, "description": desc} for name, (desc, _) in sorted(self._tools.items())
        ]

    def call(self, name: Any, args: Any) -> dict[str, Any]:
        if not isinstance(name, str) or name not in self._tools:
            raise ToolNotFoundError(f"unknown tool: {name!r}")
        if not isinstance(args, dict):
            raise ToolArgumentError("arguments must be an object")
        _, handler = self._tools[name]
        observation = handler(args)
        return {
            "tool": name,
            "args": args,
            "observation": observation,
            "observation_sha256": _sha(observation),
        }

    def _overview(self, args: dict[str, Any]) -> dict[str, Any]:
        _only(args, ())
        facts = self.facts
        return {
            "as_of": facts["as_of"],
            "quote_id": facts["quote"]["quote_id"],
            "quote": {key: facts["quote"][key] for key in ("quote_id", "vendor", "area_sqm")},
            "counts": facts["counts"],
            "totals": facts["totals"],
            "level": facts["level"],
            "verdict": facts["verdict"],
            "item_ids": list(facts["item_ids"]),
        }

    def _quote_detail(self, args: dict[str, Any]) -> dict[str, Any]:
        _only(args, ())
        return {**self.facts["quote"], "lines": list(self.facts["lines"])}

    def _line_detail(self, args: dict[str, Any]) -> dict[str, Any]:
        line_id = _str(args, "line_id")
        _only(args, ("line_id",))
        row = self._lines.get(line_id)
        if row is None:
            raise ToolArgumentError(f"unknown line_id: {line_id}")
        return dict(row)

    def _item_detail(self, args: dict[str, Any]) -> dict[str, Any]:
        item_id = _str(args, "item_id")
        _only(args, ("item_id",))
        row = self._items.get(item_id)
        if row is None:
            raise ToolArgumentError(f"unknown item_id: {item_id}")
        return dict(row)

    def _reference_detail(self, args: dict[str, Any]) -> dict[str, Any]:
        key = _str(args, "item_key")
        _only(args, ("item_key",))
        row = self._prices.get(key)
        if row is None:
            raise ToolArgumentError(f"unknown item_key: {key}")
        return dict(row)

    def _scope_detail(self, args: dict[str, Any]) -> dict[str, Any]:
        _only(args, ())
        return {
            "required_scope": list(self.facts["reference"]["required_scope"]),
            "optional_scope": list(self.facts["reference"]["optional_scope"]),
        }

    def _source_lookup(self, args: dict[str, Any]) -> dict[str, Any]:
        source_id = _str(args, "source_id")
        _only(args, ("source_id",))
        if not source_id.startswith("S") or not source_id[1:].isdigit():
            raise ToolArgumentError("source_id must look like S1")
        position = int(source_id[1:]) - 1
        if position < 0 or position >= len(self.source_refs):
            raise ToolArgumentError(f"unknown source: {source_id}")
        return {"source_id": source_id, **self.source_refs[position]}
