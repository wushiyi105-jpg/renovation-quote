"""Shared fixtures for renovation_quote tests."""
from __future__ import annotations

import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SAMPLE_PATH = ROOT / "examples" / "renovation-quote-case.json"


class ModelState:
    def __init__(self) -> None:
        self.status = 200
        self.content: str | None = None
        self.raw: str | None = None
        self.delay = 0.0
        self.requests = 0
        self.queue: list[str] = []
        self.last_headers: dict[str, str] = {}
        self.exchanges: list[dict] = []

    def enqueue(self, content) -> None:
        if isinstance(content, str):
            self.queue.append(content)
        else:
            self.queue.append(json.dumps(content, ensure_ascii=False))


@pytest.fixture
def sample_case() -> dict:
    import copy

    return copy.deepcopy(json.loads(SAMPLE_PATH.read_text(encoding="utf-8")))


@pytest.fixture
def model_state() -> ModelState:
    return ModelState()


@pytest.fixture
def model_server(model_state: ModelState):
    state = model_state

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self) -> None:  # noqa: N802
            state.requests += 1
            state.last_headers = {
                key.lower(): value for key, value in self.headers.items()
            }
            length = int(self.headers.get("Content-Length", "0"))
            request_body = self.rfile.read(length).decode("utf-8")
            if state.delay:
                import time

                time.sleep(state.delay)
            content = state.queue.pop(0) if state.queue else state.content
            if state.raw is not None:
                body = state.raw
            else:
                body = json.dumps(
                    {"choices": [{"message": {"content": content or ""}}]},
                    ensure_ascii=False,
                )
            data = body.encode("utf-8")
            try:
                request_obj = json.loads(request_body) if request_body else None
            except json.JSONDecodeError:
                request_obj = request_body
            try:
                response_obj = json.loads(body)
            except json.JSONDecodeError:
                response_obj = body
            state.exchanges.append(
                {
                    "path": self.path,
                    "authorization": self.headers.get("Authorization", ""),
                    "request": request_obj,
                    "response": response_obj,
                }
            )
            self.send_response(state.status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def log_message(self, *args) -> None:  # noqa: ANN002
            return

    server = HTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    yield f"http://127.0.0.1:{server.server_port}/v1"
    server.shutdown()
    thread.join(timeout=5)


@pytest.fixture
def model_env(monkeypatch, model_server: str, tmp_path: Path) -> dict[str, str]:
    env = {
        "RENOVATION_QUOTE_MODEL_BASE_URL": model_server,
        "RENOVATION_QUOTE_MODEL_API_KEY": "synthetic-key",
        "RENOVATION_QUOTE_MODEL_NAME": "synthetic-model",
        "RENOVATION_QUOTE_DB": str(tmp_path / "sheets.sqlite3"),
    }
    for key, value in env.items():
        monkeypatch.setenv(key, value)
    for key in ("LLM_BASE_URL", "LLM_MODEL", "LLM_API_KEY", "LLM_TIMEOUT_SECONDS"):
        monkeypatch.setenv(key, "")
    monkeypatch.delenv("RENOVATION_QUOTE_SYNTHETIC_EVIDENCE", raising=False)
    monkeypatch.delenv("RENOVATION_QUOTE_AGENT_EVIDENCE", raising=False)
    return env
