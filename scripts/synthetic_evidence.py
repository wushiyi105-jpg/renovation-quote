"""Run the renovation_quote pipeline against a local stub model and write evidence."""
from __future__ import annotations

import json
import os
import sys
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))
sys.path.insert(0, str(REPO / "tests"))

from fixture_model import valid_output  # noqa: E402

from renovation_quote.domain.engine import run_report  # noqa: E402
from renovation_quote.domain.facts import build_facts  # noqa: E402
from renovation_quote.domain.store import SheetStore  # noqa: E402

SAMPLE = REPO / "examples" / "renovation-quote-case.json"


def main() -> int:
    case = json.loads(SAMPLE.read_text(encoding="utf-8"))
    facts = build_facts(case)
    content = json.dumps(valid_output(facts), ensure_ascii=False)

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self) -> None:  # noqa: N802
            length = int(self.headers.get("Content-Length", "0"))
            self.rfile.read(length)
            body = json.dumps(
                {"choices": [{"message": {"content": content}}]}, ensure_ascii=False
            ).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *args) -> None:  # noqa: ANN002
            return

    server = HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{server.server_port}/v1"

    os.environ["RENOVATION_QUOTE_MODEL_BASE_URL"] = base
    os.environ["RENOVATION_QUOTE_MODEL_API_KEY"] = "synthetic-key"
    os.environ["RENOVATION_QUOTE_MODEL_NAME"] = "synthetic-model"
    os.environ.setdefault("RENOVATION_QUOTE_DB", "build/renovation-quote.sqlite3")

    store = SheetStore()
    record, gate = run_report(case, store=store)
    target = Path(os.environ.get("RENOVATION_QUOTE_SYNTHETIC_EVIDENCE", ""))
    size = target.stat().st_size if target.exists() else 0
    print(
        f"report_id={record['report_id']} gate={gate['passed']} checks={gate['checks_count']} "
        f"evidence_bytes={size}"
    )
    server.shutdown()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
