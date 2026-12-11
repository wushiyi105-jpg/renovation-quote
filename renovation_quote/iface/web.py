"""FastAPI entry point for renovation_quote."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import HTMLResponse, PlainTextResponse
from fastapi.templating import Jinja2Templates

from renovation_quote import __version__
from renovation_quote.domain import spec
from renovation_quote.domain.engine import (
    CaseValidationError,
    ConfirmedVersionError,
    EditsRejected,
    FactsError,
    GateFailure,
    ReportNotFound,
    TamperError,
    apply_edits,
    build_draft,
    confirm_report,
    run_report,
)
from renovation_quote.domain.model import (
    ModelConfigError,
    ModelHTTPError,
    ModelOutputError,
    ModelTimeout,
)
from renovation_quote.domain.store import SheetStore

app = FastAPI(title="装修核价", version=__version__)
templates = Jinja2Templates(directory=str(Path(__file__).resolve().parents[1] / "templates"))
SAMPLE = Path(__file__).resolve().parents[2] / "examples" / "renovation-quote-case.json"


def _store() -> SheetStore:
    return SheetStore()


def _row(report_id: str) -> dict[str, Any]:
    row = _store().get(report_id)
    if row is None:
        raise HTTPException(status_code=404, detail=f"unknown report_id: {report_id}")
    return row


@app.get("/", response_class=HTMLResponse)
def index(request: Request) -> HTMLResponse:
    store = _store()
    return templates.TemplateResponse(
        request=request,
        name="index.html",
        context={
            "title": "装修核价",
            "difference": spec.DIFFERENCE,
            "model_task": spec.MODEL_TASK,
            "artifact": spec.ARTIFACT_KIND,
            "stage": "B · 模型参与 + 20 项门禁",
            "stats": store.summary(),
            "rows": store.list(),
            "gates": spec.GATE_CHECKS,
        },
    )


@app.post("/intake")
def intake(case: dict[str, Any]) -> dict[str, Any]:
    try:
        return build_draft(case)
    except CaseValidationError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@app.post("/reports")
def create_report(case: dict[str, Any]) -> dict[str, Any]:
    try:
        record, gate = run_report(case)
    except (CaseValidationError, FactsError) as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except ModelConfigError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except (ModelTimeout, ModelHTTPError, ModelOutputError) as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc
    except GateFailure as exc:
        raise HTTPException(
            status_code=422,
            detail={
                "message": "gate failed",
                "failed": exc.gate["failed"],
                "report_id": exc.record["report_id"],
            },
        ) from exc
    return {
        "report_id": record["report_id"],
        "status": record["status"],
        "gates": gate["checks_count"],
        "items": record["item_count"],
    }


@app.get("/reports")
def list_reports() -> dict[str, Any]:
    return {"rows": _store().list(), "stats": _store().summary()}


@app.get("/reports/{report_id}")
def get_report(report_id: str) -> dict[str, Any]:
    return _row(report_id)


@app.get("/reports/{report_id}/page", response_class=HTMLResponse)
def get_page(request: Request, report_id: str) -> HTMLResponse:
    row = _row(report_id)
    return templates.TemplateResponse(
        request=request,
        name="card.html",
        context={"row": row, "gates": spec.GATE_CHECKS, "diff": spec.DIFFERENCE},
    )


@app.get("/reports/{report_id}/sheet", response_class=PlainTextResponse)
def get_sheet(report_id: str) -> PlainTextResponse:
    return PlainTextResponse(_row(report_id)["markdown"], media_type="text/markdown; charset=utf-8")


@app.post("/reports/{report_id}/edits")
def edit_report(report_id: str, patch: dict[str, Any]) -> dict[str, Any]:
    try:
        record = apply_edits(report_id, patch)
    except ReportNotFound as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ConfirmedVersionError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except EditsRejected as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {
        "report_id": record["report_id"],
        "version": record["version"],
        "status": record["status"],
    }


@app.post("/reports/{report_id}/confirm")
def confirm_report_endpoint(report_id: str) -> dict[str, Any]:
    try:
        row = confirm_report(report_id)
    except ReportNotFound as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except TamperError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    return {"report_id": row["report_id"], "status": row["status"]}


@app.post("/sample")
def sample() -> dict[str, Any]:
    case = json.loads(SAMPLE.read_text(encoding="utf-8"))
    try:
        record, gate = run_report(case)
    except ModelConfigError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except (ModelTimeout, ModelHTTPError, ModelOutputError) as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc
    except GateFailure as exc:
        raise HTTPException(status_code=422, detail={"failed": exc.gate["failed"]}) from exc
    return {
        "report_id": record["report_id"],
        "status": record["status"],
        "gates": gate["checks_count"],
        "items": record["item_count"],
    }


@app.get("/healthz")
def healthz() -> dict[str, str]:
    return {"status": "ok", "version": __version__, "gates": str(spec.GATE_CHECKS)}
