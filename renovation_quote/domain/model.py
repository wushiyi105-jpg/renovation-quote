"""Runtime model client for renovation-quote check sheet."""
from __future__ import annotations

import json
import os
import urllib.error
import urllib.request
from dataclasses import dataclass
from typing import Any

from renovation_quote.domain import spec

SYSTEM_PROMPT = """你是业主侧的装修报价核价助手：程序已算好全部金额与差异条目，
你只做归因、动作与补项建议。

硬规则：
1. findings 的 item_id 必须与输入 item_ids 完全一致，不得增删、改名或合并，顺序也要一致。
2. reason_code 必须照抄该条目给出的 reason_code，不得自创代码。
3. amount_text 必须照抄该条目的 amount_text，不得改写金额或另算数字。
4. attribution 写 20-100 字，说明这类差异在报价里通常是怎么产生的，必须提到该条目的
   锚点数字（工程量与单价，或漏项的估算工程量与参照单价），不得引入新数字。
5. action 写 10-120 字，给业主可执行的核对或议价动作，必须包含核对、复核、复算、比价、
   议价、索要中的至少一个动作词，并带上要核对的数字。
6. evidence 必须照抄该条目的 evidence，不得改写原文。
7. note 写 20-100 字，说明判断边界与需要向装修公司索要的凭证，并带上该条目 item_id。
8. summary 写 150-450 字，必须原样包含：报价单编号、核价等级、待解释 N 项、阻断 B 条、
   申报总额、应报总额、超付金额、超付比例、建筑面积、损耗上限，数字全部照抄输入。
9. addendum 只能从输入 candidates 中挑选 2-5 条应补报价项，add_key 与 expected_amount
   必须照抄候选值；checks 写发布前核对动作，risks 写业主风险提示。
10. 你只做归因、动作与补项建议，不改工程量、单价、损耗、金额、总额与核价等级，
    不替业主做签约、付款或让步决定。"""


class ModelConfigError(RuntimeError):
    """Raised when runtime model configuration is missing."""


class ModelTimeout(RuntimeError):
    """Raised when the model call times out."""


class ModelHTTPError(RuntimeError):
    """Raised when the model endpoint returns a non-2xx response."""


class ModelOutputError(RuntimeError):
    """Raised when the model output cannot be parsed as the expected envelope."""


@dataclass(frozen=True)
class ModelConfig:
    base_url: str
    api_key: str
    model: str
    timeout: float = 60.0

    @classmethod
    def from_env(cls) -> ModelConfig:
        """Compatibility helper for stage-A tests; business paths use resolve_config()."""
        base_url = os.environ.get("RENOVATION_QUOTE_MODEL_BASE_URL", "").strip()
        api_key = os.environ.get("RENOVATION_QUOTE_MODEL_API_KEY", "").strip()
        model = os.environ.get("RENOVATION_QUOTE_MODEL_NAME", "").strip()
        if not base_url or not api_key or not model:
            raise ModelConfigError(
                "RENOVATION_QUOTE_MODEL_BASE_URL / RENOVATION_QUOTE_MODEL_API_KEY / "
                "RENOVATION_QUOTE_MODEL_NAME must be set"
            )
        timeout = float(os.environ.get("RENOVATION_QUOTE_MODEL_TIMEOUT", "60") or 60)
        return cls(base_url=base_url, api_key=api_key, model=model, timeout=timeout)


def resolve_config() -> ModelConfig:
    """Resolve the effective per-field configuration on every call."""
    from renovation_quote.domain.ai_settings import effective_config

    return effective_config()


class HttpTransport:
    """Single-shot JSON POST to an OpenAI-compatible chat endpoint."""

    def __init__(self, config: ModelConfig) -> None:
        self.config = config
        self.requests_made = 0

    def _headers(self) -> dict[str, str]:
        headers = {"Content-Type": "application/json"}
        api_key = self.config.api_key.strip()
        if api_key:
            headers["Authorization"] = f"Bearer {api_key}"
        return headers

    def post(self, messages: list[dict[str, str]]) -> dict[str, Any]:
        payload = json.dumps(
            {"model": self.config.model, "messages": messages, "temperature": 0.2},
            ensure_ascii=False,
        ).encode("utf-8")
        request = urllib.request.Request(
            self.config.base_url.rstrip("/") + "/chat/completions",
            data=payload,
            headers=self._headers(),
            method="POST",
        )
        self.requests_made += 1
        try:
            with urllib.request.urlopen(request, timeout=self.config.timeout) as response:
                body = response.read().decode("utf-8")
        except TimeoutError as exc:
            raise ModelTimeout("model call timed out") from exc
        except urllib.error.HTTPError as exc:
            raise ModelHTTPError(f"model endpoint returned HTTP {exc.code}") from exc
        except urllib.error.URLError as exc:
            raise ModelHTTPError(f"model endpoint unreachable: {exc.reason}") from exc
        try:
            return json.loads(body)
        except json.JSONDecodeError as exc:
            raise ModelOutputError("model response is not JSON") from exc


def build_messages(facts: dict[str, Any]) -> list[dict[str, str]]:
    payload = {
        "as_of": facts["as_of"],
        "quote": {
            "quote_id": facts["quote"]["quote_id"],
            "vendor": facts["quote"]["vendor"],
            "district": facts["quote"]["district"],
            "area_sqm": facts["quote"]["area_sqm"],
            "contract_type": facts["quote"]["contract_type"],
        },
        "reference": {
            "name": facts["reference"]["name"],
            "version": facts["reference"]["version"],
            "as_of": facts["reference"]["as_of"],
        },
        "lines": [
            {
                "line_id": line["line_id"],
                "label": line["label"],
                "unit": line["unit"],
                "quantity": line["quantity"],
                "unit_price": line["unit_price"],
                "loss_rate": line["loss_rate"],
                "declared_amount": line["declared_amount"],
                "recalc": line["recalc"],
            }
            for line in facts["lines"]
        ],
        "items": facts["items"],
        "item_ids": facts["item_ids"],
        "totals": facts["totals"],
        "level": facts["level"],
        "verdict": facts["verdict"],
        "anchors": facts["anchors"],
        "counts": facts["counts"],
        "candidates": facts["addendum_candidates"],
        "output_schema": {
            "summary": "string",
            "findings": [
                {
                    "item_id": "string",
                    "reason_code": "string",
                    "attribution": "string",
                    "amount_text": "string",
                    "action": "string",
                    "evidence": "string",
                    "note": "string",
                }
            ],
            "addendum": [
                {
                    "add_key": "string",
                    "label": "string",
                    "expected_amount": "string",
                    "rationale": "string",
                }
            ],
            "checks": ["string"],
            "risks": ["string"],
        },
    }
    return [
        {"role": "system", "content": SYSTEM_PROMPT},
        {
            "role": "user",
            "content": (
                "下面是程序算出的报价事实、差异条目与补项候选，"
                "请只输出 JSON 对象，不要输出其他文字：\n"
                + json.dumps(payload, ensure_ascii=False, indent=2)
            ),
        },
    ]


def parse_envelope(payload: dict[str, Any]) -> str:
    try:
        choices = payload["choices"]
        content = choices[0]["message"]["content"]
    except (KeyError, IndexError, TypeError) as exc:
        raise ModelOutputError("response misses choices[0].message.content") from exc
    if not isinstance(content, str) or not content.strip():
        raise ModelOutputError("model content is empty")
    return content.strip()


def parse_output(content: str) -> dict[str, Any]:
    text = content.strip()
    if text.startswith("```"):
        lines = text.splitlines()
        if len(lines) >= 3 and lines[-1].strip().startswith("```"):
            text = "\n".join(lines[1:-1])
    try:
        data = json.loads(text)
    except json.JSONDecodeError as exc:
        raise ModelOutputError("model content is not a JSON object") from exc
    if not isinstance(data, dict):
        raise ModelOutputError("model output must be a JSON object")
    missing = [key for key in spec.OUTPUT_KEYS if key not in data]
    if missing:
        raise ModelOutputError(f"model output misses keys: {missing}")
    for key in ("findings", "addendum", "checks", "risks"):
        if not isinstance(data[key], list):
            raise ModelOutputError(f"{key} must be an array")
    if not isinstance(data["summary"], str):
        raise ModelOutputError("summary must be a string")
    return data


def generate(config: ModelConfig, facts: dict[str, Any]) -> tuple[dict[str, Any], int]:
    transport = HttpTransport(config)
    raw = transport.post(build_messages(facts))
    output = parse_output(parse_envelope(raw))
    return output, transport.requests_made


def probe_model(config: ModelConfig | None = None) -> dict[str, Any]:
    """Send one minimal request to verify the runtime model configuration."""
    config = config or resolve_config()
    transport = HttpTransport(config)
    envelope = transport.post(
        [{"role": "user", "content": '只回复 {"status":"ok"}，不要输出其他文字。'}]
    )
    content = parse_envelope(envelope)
    return {"status": "ok", "detail": content[:80], "requests": transport.requests_made}
