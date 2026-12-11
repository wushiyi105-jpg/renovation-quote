"""Model client tests: message payload, parsing and transport failures."""
from __future__ import annotations

import json

import pytest

from renovation_quote.domain import model as model_mod
from renovation_quote.domain.facts import build_facts
from tests.fixture_model import valid_output


def _facts(sample_case: dict) -> dict:
    return build_facts(sample_case)


def test_config_from_env_requires_three_values(monkeypatch) -> None:
    for key in (
        "RENOVATION_QUOTE_MODEL_BASE_URL",
        "RENOVATION_QUOTE_MODEL_API_KEY",
        "RENOVATION_QUOTE_MODEL_NAME",
    ):
        monkeypatch.delenv(key, raising=False)
    with pytest.raises(model_mod.ModelConfigError):
        model_mod.ModelConfig.from_env()


def test_config_reads_timeout(monkeypatch) -> None:
    monkeypatch.setenv("RENOVATION_QUOTE_MODEL_BASE_URL", "http://127.0.0.1:1/v1")
    monkeypatch.setenv("RENOVATION_QUOTE_MODEL_API_KEY", "k")
    monkeypatch.setenv("RENOVATION_QUOTE_MODEL_NAME", "m")
    monkeypatch.setenv("RENOVATION_QUOTE_MODEL_TIMEOUT", "7")
    config = model_mod.ModelConfig.from_env()
    assert config.timeout == 7.0
    assert config.base_url.endswith("/v1")


def test_build_messages_carries_items_and_candidates(sample_case: dict) -> None:
    facts = _facts(sample_case)
    messages = model_mod.build_messages(facts)
    assert messages[0]["role"] == "system"
    assert "不得改数字" in messages[0]["content"] or "不改工程量" in messages[0]["content"]
    payload = json.loads(messages[1]["content"].split("\n", 1)[1])
    assert payload["item_ids"] == facts["item_ids"]
    assert payload["candidates"][0]["add_key"] == "WATERPROOF"
    assert payload["totals"]["overpay_text"] == "6304.00"
    assert payload["output_schema"]["findings"][0]["item_id"] == "string"


def test_parse_output_accepts_json_fence(sample_case: dict) -> None:
    facts = _facts(sample_case)
    content = "```json\n" + json.dumps(valid_output(facts), ensure_ascii=False) + "\n```"
    parsed = model_mod.parse_output(content)
    assert parsed["findings"][0]["item_id"] == "AR-01"


def test_parse_output_rejects_missing_key(sample_case: dict) -> None:
    facts = _facts(sample_case)
    payload = valid_output(facts)
    payload.pop("addendum")
    with pytest.raises(model_mod.ModelOutputError):
        model_mod.parse_output(json.dumps(payload, ensure_ascii=False))


def test_parse_output_rejects_non_array(sample_case: dict) -> None:
    facts = _facts(sample_case)
    payload = valid_output(facts)
    payload["checks"] = "核对"
    with pytest.raises(model_mod.ModelOutputError):
        model_mod.parse_output(json.dumps(payload, ensure_ascii=False))


def test_parse_output_rejects_bad_json() -> None:
    with pytest.raises(model_mod.ModelOutputError):
        model_mod.parse_output("{not json}")


def test_parse_output_rejects_string_summary() -> None:
    with pytest.raises(model_mod.ModelOutputError):
        model_mod.parse_output(
            json.dumps({"summary": 1, "findings": [], "addendum": [], "checks": [], "risks": []})
        )


def test_parse_envelope_requires_choices() -> None:
    with pytest.raises(model_mod.ModelOutputError):
        model_mod.parse_envelope({"choices": []})


def test_parse_envelope_rejects_empty_content() -> None:
    with pytest.raises(model_mod.ModelOutputError):
        model_mod.parse_envelope({"choices": [{"message": {"content": "  "}}]})


def test_generate_posts_once_and_parses(sample_case: dict, model_env, model_state) -> None:
    facts = _facts(sample_case)
    model_state.content = json.dumps(valid_output(facts), ensure_ascii=False)
    config = model_mod.ModelConfig.from_env()
    output, requests = model_mod.generate(config, facts)
    assert requests == 1
    assert model_state.requests == 1
    assert output["findings"][0]["reason_code"] == "AMOUNT_MISMATCH"


def test_http_error_is_wrapped(sample_case: dict, model_env, model_state) -> None:
    facts = _facts(sample_case)
    model_state.status = 500
    model_state.content = "boom"
    config = model_mod.ModelConfig.from_env()
    with pytest.raises(model_mod.ModelHTTPError):
        model_mod.generate(config, facts)


def test_bad_body_is_wrapped(sample_case: dict, model_env, model_state) -> None:
    facts = _facts(sample_case)
    model_state.raw = "<html>not json</html>"
    config = model_mod.ModelConfig.from_env()
    with pytest.raises(model_mod.ModelOutputError):
        model_mod.generate(config, facts)


def test_timeout_is_wrapped(sample_case: dict, model_env, model_state, monkeypatch) -> None:
    facts = _facts(sample_case)
    monkeypatch.setenv("RENOVATION_QUOTE_MODEL_TIMEOUT", "0.2")
    model_state.delay = 1.0
    config = model_mod.ModelConfig.from_env()
    with pytest.raises(model_mod.ModelTimeout):
        model_mod.generate(config, facts)
