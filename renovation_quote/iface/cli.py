"""Typer command line for renovation_quote."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Annotated

import typer
from rich.console import Console

from renovation_quote import __version__
from renovation_quote.domain import ai_settings, spec
from renovation_quote.domain.agent import confirm_agent, run_agent_report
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
    load_case,
    run_report,
)
from renovation_quote.domain.model import (
    ModelConfigError,
    ModelHTTPError,
    ModelOutputError,
    ModelTimeout,
)
from renovation_quote.domain.plan import PlanError
from renovation_quote.domain.store import SheetStore

app = typer.Typer(help="装修核价：业主侧报价核对工具")
console = Console()


def _fail(message: str, code: int) -> None:
    console.print(f"[red]{message}[/red]")
    raise typer.Exit(code)


@app.command()
def intake(
    input_path: Annotated[Path, typer.Option("--input", "-i", exists=True, dir_okay=False)],
    out: Annotated[Path, typer.Option("--out", "-o", dir_okay=False)],
) -> None:
    """Validate a case and write a model-pending draft."""
    try:
        case = load_case(input_path)
        draft = build_draft(case)
    except (CaseValidationError, json.JSONDecodeError, OSError) as exc:
        _fail(f"输入无效：{exc}", 2)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(draft, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    console.print(f"[green]已写出草稿：{out}[/green]")
    console.print("状态：model_pending（尚未调用模型）")


@app.command()
def run(
    input_path: Annotated[Path, typer.Option("--input", "-i", exists=True, dir_okay=False)],
    db: Annotated[Path | None, typer.Option("--db", dir_okay=False)] = None,
) -> None:
    """Call the runtime model, gate the output and persist the revision sheet."""
    store = SheetStore(db)
    try:
        case = load_case(input_path)
        record, gate = run_report(case, store=store)
    except (CaseValidationError, FactsError) as exc:
        _fail(f"输入无效：{exc}", 2)
    except ModelConfigError as exc:
        _fail(f"模型未配置：{exc}", 3)
    except (ModelTimeout, ModelHTTPError, ModelOutputError) as exc:
        _fail(f"模型调用失败：{exc}", 3)
    except GateFailure as exc:
        console.print(f"[red]门禁未通过：{exc.gate['failed']}[/red]")
        raise typer.Exit(4) from exc
    console.print(f"门禁 {gate['checks_count']} 项全部通过")
    console.print(
        f"修订对照完成：{record['report_id']} 版本 {record['version']} "
        f"状态 {record['status']} 条目 {record['item_count']} 项 阻断 {record['blocking']} 条"
    )


@app.command()
def show(report_id: Annotated[str, typer.Option("--report-id", "-r")]) -> None:
    """Print the stored revision sheet markdown."""
    row = SheetStore().get(report_id)
    if row is None:
        _fail(f"未找到修订对照：{report_id}", 5)
    console.print(row["markdown"])


@app.command()
def export(
    report_id: Annotated[str, typer.Option("--report-id", "-r")],
    out: Annotated[Path, typer.Option("--out", "-o", dir_okay=False)],
) -> None:
    """Write the stored revision sheet markdown to a file."""
    row = SheetStore().get(report_id)
    if row is None:
        _fail(f"未找到修订对照：{report_id}", 5)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(row["markdown"], encoding="utf-8")
    console.print(f"[green]已导出：{out}[/green]")


@app.command()
def revise(
    report_id: Annotated[str, typer.Option("--report-id", "-r")],
    edits: Annotated[Path, typer.Option("--edits", exists=True, dir_okay=False)],
) -> None:
    """Apply a JSON patch to a sheet and re-run the gates."""
    patch = json.loads(edits.read_text(encoding="utf-8"))
    try:
        record = apply_edits(report_id, patch)
    except ReportNotFound:
        _fail(f"未找到修订对照：{report_id}", 5)
    except ConfirmedVersionError as exc:
        _fail(f"已确认版本不可改：{exc}", 5)
    except EditsRejected as exc:
        _fail(f"改稿被拒：{exc}", 4)
    except TamperError as exc:
        _fail(f"存储对象校验失败：{exc}", 5)
    console.print(
        f"已生成新版本：{record['report_id']} 版本 {record['version']} 状态 {record['status']}"
    )


@app.command()
def confirm(report_id: Annotated[str, typer.Option("--report-id", "-r")]) -> None:
    """Confirm a sheet after re-checking its proof digest."""
    try:
        row = confirm_report(report_id)
    except ReportNotFound:
        _fail(f"未找到修订对照：{report_id}", 5)
    except TamperError as exc:
        _fail(f"复核失败：{exc}", 5)
    console.print(f"已确认：{row['report_id']} 状态 {row['status']}")


@app.command()
def history() -> None:
    """List stored revision sheets."""
    rows = SheetStore().list()
    if not rows:
        console.print("暂无修订对照")
        return
    for row in rows:
        console.print(
            f"{row['report_id']} v{row['version']} {row['status']} "
            f"条目 {row['item_count']} 阻断 {row['blocking']} {row['updated_at']}"
        )


@app.command()
def doctor() -> None:
    """Report package, sample and gate availability."""
    sample = Path(__file__).resolve().parents[2] / "examples" / "renovation-quote-case.json"
    console.print(f"package=renovation_quote version={__version__}")
    console.print(f"gates={spec.GATE_CHECKS}")
    console.print(f"sample={'ok' if sample.exists() else 'missing'} path={sample}")
    if not sample.exists():
        raise typer.Exit(1)


if __name__ == "__main__":
    app()

@app.command()
def agent(
    input_path: Annotated[Path, typer.Option("--input", "-i", exists=True, dir_okay=False)],
    db: Annotated[Path | None, typer.Option("--db", dir_okay=False)] = None,
) -> None:
    """Let the runtime model read evidence via tools, then write and gate the sheet."""
    store = SheetStore(db)
    try:
        case = load_case(input_path)
        record = run_agent_report(case, store=store)
    except (CaseValidationError, FactsError, PlanError) as exc:
        _fail(f"输入或计划无效：{exc}", 2)
    except ModelConfigError as exc:
        _fail(f"模型未配置：{exc}", 3)
    except (ModelTimeout, ModelHTTPError, ModelOutputError) as exc:
        _fail(f"模型调用失败：{exc}", 3)
    plan = record.get("agent_plan") or {}
    console.print(f"门禁 {record['marks']['checks_count']} 项全部通过")
    console.print(
        f"修订对照完成：{record['report_id']} 步骤 {plan.get('summary', {}).get('step_count', 0)} "
        f"工具 {plan.get('summary', {}).get('tool_calls', 0)}"
    )


settings_app = typer.Typer(help="BYOK 模型设置")


@settings_app.command("show")
def settings_show() -> None:
    console.print(json.dumps(ai_settings.settings_view(), ensure_ascii=False, indent=2))


@settings_app.command("set")
def settings_set(
    base_url: Annotated[str, typer.Option("--base-url")],
    model: Annotated[str, typer.Option("--model")],
    api_key: Annotated[str, typer.Option("--api-key")] = "",
) -> None:
    view = ai_settings.save_settings(base_url, model, api_key or None)
    console.print(json.dumps(view, ensure_ascii=False, indent=2))


@settings_app.command("clear")
def settings_clear() -> None:
    console.print(json.dumps(ai_settings.clear_key(), ensure_ascii=False, indent=2))


@settings_app.command("probe")
def settings_probe() -> None:
    console.print(json.dumps(ai_settings.probe_saved(), ensure_ascii=False, indent=2))


app.add_typer(settings_app, name="settings")


@app.command()
def confirm_agent_plan(report_id: Annotated[str, typer.Option("--report-id", "-r")]) -> None:
    """Confirm an agent sheet after replaying every tool observation."""
    try:
        row = confirm_agent(report_id)
    except ReportNotFound:
        _fail(f"未找到修订对照：{report_id}", 5)
    except TamperError as exc:
        _fail(f"复核失败：{exc}", 5)
    console.print(f"已确认：{row['report_id']} 状态 {row['status']}")
