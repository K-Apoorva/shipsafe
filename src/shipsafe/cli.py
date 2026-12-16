"""The `shipsafe` command."""

import sys
import webbrowser
from itertools import groupby
from pathlib import Path
from typing import Annotated

import typer
from dotenv import load_dotenv

from shipsafe.cases import load_cases
from shipsafe.dashboard import Entry, load_history, record, render
from shipsafe.evaluate import Settings, evaluate_settings, load_settings
from shipsafe.gate import NotComparable, below_minimum, judge
from shipsafe.scoring import CaseReport, Report, fingerprint

app = typer.Typer(no_args_is_help=True, add_completion=False, pretty_exceptions_show_locals=False)


@app.callback()
def main():
    """Checks that an AI agent has not become worse."""
    for stream in (sys.stdout, sys.stderr):
        # Answers can hold characters that a Windows console or log file cannot show.
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(errors="replace")


def failed_scores(case: CaseReport) -> list[str]:
    names = case.runs[0].scores
    return [
        f"{name} {sum(run.scores[name] for run in case.runs)}/{len(case.runs)}" for name in names if case.rate(name) < 1
    ]


def show_case(case: CaseReport) -> None:
    failed = failed_scores(case)
    typer.echo(f"  {case.id}  {'failed: ' + ', '.join(failed) if failed else 'ok'}")


def show_report(report: Report) -> None:
    typer.echo("\nScores")
    for name, value in report.scores.items():
        typer.echo(f"  {name.replace('_', ' '):<22}{value:>5.0%}")
    cost = "unknown" if report.cost_per_answer_usd is None else f"${report.cost_per_answer_usd:.5f}"
    typer.echo(f"  {'median time':<22}{report.median_seconds:>5.1f} s")
    typer.echo(f"  {'cost per answer':<22}  {cost}")

    failed = [case for case in report.cases if failed_scores(case)]
    if not failed:
        return
    typer.echo("\nCases that failed at least once")
    for case in failed:
        run = next(run for run in case.runs if not all(run.scores.values()))
        typer.echo(f"  {case.id}  {case.question}")
        typer.echo(f"    failed:    {', '.join(failed_scores(case))}")
        typer.echo(f"    answered:  {run.result.answer}")
        if run.note:
            typer.echo(f"    list:      {run.note}")
        if "citations" in run.scores:
            typer.echo(f"    cited:     {', '.join(run.result.cited) or 'nothing'}")


ConfigOption = Annotated[Path, typer.Option("--config", help="Which agent and cases to test.")]
RepeatsOption = Annotated[int | None, typer.Option("--repeats", min=1, help="Runs of each case.")]
NoteOption = Annotated[str, typer.Option("--note", help="What changed, such as 'shorter prompt'. Shown on the dashboard.")]
ReportOption = Annotated[
    Path | None,
    typer.Option("--report", help="Where the full report is kept.", show_default="reports/latest.json beside the config"),
]
ResumeOption = Annotated[
    bool, typer.Option("--resume", help="Continue a run that stopped. Only if the agent has not changed since.")
]
CONFIG = Path("shipsafe.yaml")
REPORT = Path("reports/latest.json")  # in the config's folder, so agents do not share one


def stop(message: str) -> typer.Exit:
    """Exit code 2: the check could not be done. Exit code 1 is kept for a blocked release."""
    typer.echo(f"\n{message}", err=True)
    return typer.Exit(2)


def read_settings(config: Path) -> Settings:
    try:
        return load_settings(config)
    except (OSError, ValueError, TypeError) as e:
        raise stop(f"Could not read {config}. {e}")


def read_report(path: Path, missing: str) -> Report:
    if not path.exists():
        raise stop(missing)
    try:
        return Report.model_validate_json(path.read_text(encoding="utf-8"))
    except ValueError as e:
        raise stop(f"{path} is not a report this version can read. {e}")


def run_evaluation(
    settings: Settings, config: Path, repeats: int | None, out: Path, resume: bool, only: str | None = None
) -> Report:
    load_dotenv(config.parent / ".env")
    if repeats:
        settings.repeats = repeats
    typer.echo(f"Testing {settings.agent}, {settings.repeats} run(s) of each case")
    saved = out.with_name("unfinished.json")
    try:
        report = evaluate_settings(settings, config.parent, saved, only, resume, show_case)
    except Exception as e:
        hint = " Add --resume to continue from here." if saved.exists() else ""
        raise stop(f"Stopped, so there are no scores. {type(e).__name__}: {e}{hint}")
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(report.model_dump_json(indent=2), encoding="utf-8")
    return report


@app.command("eval")
def eval_command(
    config: ConfigOption = CONFIG,
    repeats: RepeatsOption = None,
    report: ReportOption = None,
    resume: ResumeOption = False,
    only: Annotated[str | None, typer.Option(help="Run only the cases whose id starts with this.")] = None,
    note: NoteOption = "",
) -> None:
    """Run the agent on every test case and show its scores."""
    report = report or config.parent / REPORT
    measured = run_evaluation(read_settings(config), config, repeats, report, resume, only)
    record(report.parent, Entry(report=measured, note=note))
    show_report(measured)
    typer.echo(f"\nFull report: {report}")


@app.command()
def approve(config: ConfigOption = CONFIG, report: ReportOption = None) -> None:
    """Make the last `eval` the baseline that later versions are compared with."""
    report = report or config.parent / REPORT
    settings = read_settings(config)
    measured = read_report(report, f"There is no report at {report}. Run `shipsafe eval` first.")
    if measured.agent != settings.agent or measured.cases_id != fingerprint(load_cases(settings.cases)):
        raise stop("The agent or the test cases changed after that report. Run `shipsafe eval` again.")
    too_low = below_minimum(measured, settings.gate)
    if too_low:
        raise stop("Not approved: " + "; ".join(too_low) + ".")
    show_report(measured)
    settings.baseline.parent.mkdir(parents=True, exist_ok=True)
    settings.baseline.write_text(measured.model_dump_json(indent=2) + "\n", encoding="utf-8", newline="\n")
    typer.echo(f"\nApproved the run from {measured.created:%d %b %Y, %H:%M} as the baseline: {settings.baseline}")


@app.command()
def gate(
    config: ConfigOption = CONFIG,
    repeats: RepeatsOption = None,
    report: ReportOption = None,
    resume: ResumeOption = False,
    note: NoteOption = "",
) -> None:
    """Run the agent and block the release if it is worse than the baseline.

    Exit codes: 0 passed, 1 blocked, 2 could not be checked.
    """
    report = report or config.parent / REPORT
    settings = read_settings(config)
    baseline = read_report(
        settings.baseline, "There is no baseline yet. Run `shipsafe eval`, then `shipsafe approve`."
    )
    measured = run_evaluation(settings, config, repeats, report, resume)
    try:
        verdict = judge(measured, baseline, settings.gate)
    except NotComparable as e:
        record(report.parent, Entry(report=measured, note=note))
        raise stop(f"{e} Run `shipsafe eval`, then `shipsafe approve`.")
    record(report.parent, Entry(report=measured, note=note, verdict=verdict))

    typer.echo(f"\n{'':<24}{'baseline':>8}{'now':>8}")
    for name, value in measured.scores.items():
        typer.echo(f"  {name.replace('_', ' '):<22}{baseline.scores[name]:>8.0%}{value:>8.0%}")
    if verdict.broken:
        typer.echo("\nCases that got worse")
        for _, group in groupby(verdict.broken, key=lambda case: case.id):
            scores = list(group)
            changes = [f"{c.score.replace('_', ' ')} {c.before:.0%} -> {c.now:.0%}" for c in scores]
            typer.echo(f"  {scores[0].id}  {', '.join(changes)}")
            typer.echo(f"    question:  {scores[0].question}")
            typer.echo(f"    answered:  {scores[0].answer}")
            if scores[0].note:
                typer.echo(f"    list:      {scores[0].note}")
    if verdict.passed:
        typer.echo("\nPASSED. This version can be released.")
        return
    typer.echo("\nBLOCKED")
    for reason in verdict.reasons:
        typer.echo(f"  - {reason.replace('_', ' ')}")
    raise typer.Exit(1)


@app.command()
def dashboard(
    config: ConfigOption = CONFIG,
    report: ReportOption = None,
    show: Annotated[bool, typer.Option("--open", help="Open the page in your browser.")] = False,
) -> None:
    """Make a web page of every finished run, with the scores over time and the cases that failed."""
    folder = (report or config.parent / REPORT).parent
    settings = read_settings(config)
    baseline = None
    if settings.baseline.exists():
        baseline = read_report(settings.baseline, "")
    try:
        page = render(settings, fingerprint(load_cases(settings.cases)), baseline, load_history(folder))
    except ValueError as e:
        raise stop(str(e))
    out = folder / "dashboard.html"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(page, encoding="utf-8")
    typer.echo(f"Dashboard: {out}")
    if show:
        webbrowser.open(out.resolve().as_uri())
