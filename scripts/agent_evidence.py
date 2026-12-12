"""Deterministic agent evidence for CI: synthetic tool loop, replay and gates."""
from __future__ import annotations

import json
import os
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
CASE = json.loads((ROOT / "examples" / "renovation-quote-case.json").read_text(encoding="utf-8"))

from renovation_quote.domain.agent import run_agent_report  # noqa: E402
from renovation_quote.domain.facts import build_facts  # noqa: E402
from renovation_quote.domain.model import HttpTransport, ModelConfig  # noqa: E402
from renovation_quote.domain.store import SheetStore  # noqa: E402
from tests.fixture_model import valid_output  # noqa: E402

OUTPUT = valid_output(build_facts(CASE))
STEPS = [
    {"action": "tool", "tool": "quote_overview", "args": {}, "reason": "先看总览"},
    {"action": "tool", "tool": "line_detail", "args": {"line_id": "L01"}, "reason": "看登记事实"},
    {"action": "final", "output": OUTPUT, "reason": "组织报价差异与补项核对单"},
]
COUNT = {"n": 0}


class Handler(BaseHTTPRequestHandler):
    def do_POST(self) -> None:  # noqa: N802
        self.rfile.read(int(self.headers["Content-Length"]))
        step = STEPS[min(COUNT["n"], len(STEPS) - 1)]
        COUNT["n"] += 1
        body = json.dumps(
            {"choices": [{"message": {"content": json.dumps(step, ensure_ascii=False)}}]},
            ensure_ascii=False,
        ).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *_args: object) -> None:
        return


def main() -> None:
    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        record = run_agent_report(
            CASE,
            transport=HttpTransport(
                ModelConfig(
                    base_url=f"http://127.0.0.1:{server.server_address[1]}",
                    model="synthetic-agent",
                    api_key="synthetic-key",
                )
            ),
            store=SheetStore(":memory:"),
        )
    finally:
        server.shutdown()
        server.server_close()
    evidence = {
        "synthetic": True,
        "mode": "agent-tool-or-final",
        "review_id": record["report_id"],
        "status": record["status"],
        "tool_calls": record["agent_plan"]["summary"]["tool_calls"],
        "step_count": record["agent_plan"]["summary"]["step_count"],
        "tools": record["agent_plan"]["summary"]["tools"],
        "trace": record["agent_plan"]["trace"],
        "http_requests": record["agent_plan"]["http_requests"],
        "gate_checks": record["marks"]["checks_count"],
        "gate_passed": record["marks"]["passed"],
        "gate_failed": record["marks"]["failed"],
        "plan_sha256": record["plan_sha256"],
        "final_sha256": record["final_sha256"],
        "plan_bytes": len(record["markdown"].encode("utf-8")),
    }
    target = Path(
        os.environ.get("RENOVATION_QUOTE_AGENT_EVIDENCE", "evidence/agent-evidence.json")
    )
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(evidence, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({k: evidence[k] for k in ("review_id", "tool_calls", "step_count",
                                               "plan_sha256", "final_sha256")}, indent=2))


if __name__ == "__main__":
    main()
