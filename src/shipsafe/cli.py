"""The `shipsafe` command."""

import sys
import webbrowser
from datetime import datetime
from os.path import relpath
from itertools import groupby
from pathlib import Path
from typing import Annotated

import typer
from dotenv import load_dotenv
from yaml import YAMLError

from shipsafe.cases import load_cases
from shipsafe.dashboard import render
from shipsafe.evaluate import Settings, evaluate_settings, load_settings
from shipsafe.gate import NotComparable, below_minimum, judge
from shipsafe.stats import compare_cases, score_range
from shipsafe.init import find_repository, ignore_reports, plan
from shipsafe.history import Entry, Tested, find_version, load_history, never_right, record, tested_versions
from shipsafe.scoring import CaseReport, Report, fingerprint
from shipsafe.versions import Version, changed_files, changed_settings, diff, restore

app = typer.Typer(no_args_is_help=True, add_completion=False, pretty_exceptions_show_locals=False)


@app.callback()
def main():
    """Checks that an AI agent has not become worse."""
    for stream in (sys.stdout, sys.stderr):
        # Answers can hold characters that a Windows console or log file cannot show.
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(errors="replace")


def failed_scores(case: CaseReport) -> list[str]:
    passes = {name: case.passes(name) for name in case.score_names}
    return [f"{name} {sum(passed)}/{len(passed)}" for name, passed in passes.items() if not all(passed)]


def show_case(case: CaseReport) -> None:
    failed = failed_scores(case)
    typer.echo(f"  {case.id}  {'failed: ' + ', '.join(failed) if failed else 'ok'}")


def show_report(report: Report) -> None:
    typer.echo(f"\nScores{'':<21}likely range")
    for name, value in report.scores.items():
        low, high = score_range(report, name)
        typer.echo(f"  {name.replace('_', ' '):<22}{value:>5.0%}    {low:.0%} to {high:.0%}")
    cost = "unknown" if report.cost_per_answer_usd is None else f"${report.cost_per_answer_usd:.5f}"
    typer.echo(f"  {'median time':<22}{report.median_seconds:>5.1f} s")
    typer.echo(f"  {'cost per answer':<22}  {cost}")

    flaky = [case for case in report.cases if 0 < case.times_right < len(case.runs)]
    if flaky:
        shown = ", ".join(f"{case.id} ({case.times_right}/{len(case.runs)})" for case in flaky)
        typer.echo(f"\nRight in some runs only: {shown}")

    failed = [case for case in report.cases if failed_scores(case)]
    if not failed:
        return
    typer.echo("\nCases that failed at least once")
    for case in failed:
        question, run = case.failures[0]
        typer.echo(f"  {case.id}  {'[critical]  ' if case.critical else ''}{case.question}")
        typer.echo(f"    failed:    {', '.join(failed_scores(case))}")
        if question != case.question:
            typer.echo(f"    asked as:  {question}")
        typer.echo(f"    answered:  {run.result.answer}")
        if run.note:
            typer.echo(f"    list:      {run.note}")
        if "citations" in run.scores:
            typer.echo(f"    cited:     {', '.join(run.result.cited) or 'nothing'}")


def show_comparison(before: Report, now: Report, old: str, new: str) -> None:
    typer.echo(f"\n{'':<24}{old:>8}{new:>8}")
    for name, value in now.scores.items():
        was = f"{before.scores[name]:>8.0%}" if name in before.scores else f"{'-':>8}"
        typer.echo(f"  {name.replace('_', ' '):<22}{was}{value:>8.0%}")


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
RestartOption = Annotated[bool, typer.Option("--restart", help="Discard a run that stopped, and start again.")]
CONFIG = Path("shipsafe.yaml")
REPORT = Path("reports/latest.json")  # in the config's folder, so agents do not share one


def stop(message: str) -> typer.Exit:
    """Exit code 2: the check could not be done. Exit code 1 is kept for a blocked release."""
    typer.echo(f"\n{message}", err=True)
    return typer.Exit(2)


def read_settings(config: Path) -> Settings:
    try:
        return load_settings(config)
    except (OSError, ValueError, TypeError, YAMLError) as e:
        raise stop(f"Could not read {config}. {e}")


def read_report(path: Path, missing: str) -> Report:
    if not path.exists():
        raise stop(missing)
    try:
        return Report.model_validate_json(path.read_text(encoding="utf-8"))
    except ValueError as e:
        raise stop(f"{path} is not a report this version can read. {e}")


def save_baseline(settings: Settings, report: Report) -> None:
    settings.baseline.parent.mkdir(parents=True, exist_ok=True)
    settings.baseline.write_text(report.model_dump_json(indent=2) + "\n", encoding="utf-8", newline="\n")


def read_baseline(settings: Settings) -> Report | None:
    return read_report(settings.baseline, "") if settings.baseline.exists() else None


def read_current(settings: Settings) -> Version | None:
    try:
        return settings.read_version()
    except (OSError, ValueError) as e:
        raise stop(f"Could not read the agent's version. {e}")


def read_cases_id(settings: Settings) -> str:
    try:
        return fingerprint(load_cases(settings.cases))
    except (OSError, ValueError, TypeError, YAMLError) as e:
        raise stop(f"Could not read {settings.cases}. {e}")


def read_history(settings: Settings, folder: Path, baseline: Report | None) -> list[Entry]:
    try:
        return load_history(folder, settings.agent, baseline)
    except ValueError as e:
        raise stop(str(e))


def warn_never_right(settings: Settings, folder: Path) -> None:
    """Point out cases that every version got wrong: their expected answer may be the mistake."""
    try:
        tested = tested_versions(read_history(settings, folder, read_baseline(settings)))
        ids, count = never_right(tested, read_cases_id(settings))
    except typer.Exit:
        return
    if ids:
        typer.echo(
            f"\nNo version of the {count} tested got these right, even once: {', '.join(ids)}\n"
            "Check their expected answers. A wrong answer looks just like a weak agent."
        )


def pick(name: str, versions: list[Tested]) -> Tested:
    try:
        return find_version(name, versions)
    except ValueError as e:
        raise stop(str(e))


def run_evaluation(
    settings: Settings, config: Path, repeats: int | None, out: Path, resume: bool, restart: bool, only: str | None = None
) -> Report:
    saved = out.with_name("unfinished.json")
    if saved.exists() and not resume and not restart:
        raise stop("An earlier run stopped before the end. Add --resume to continue it, or --restart to discard it.")
    load_dotenv(config.parent / ".env")
    if repeats:
        settings.repeats = repeats
    typer.echo(f"Testing {settings.agent}, {settings.repeats} run(s) of each case")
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
    restart: RestartOption = False,
    only: Annotated[str | None, typer.Option(help="Run only the cases whose id starts with this.")] = None,
    note: NoteOption = "",
) -> None:
    """Run the agent on every test case and show its scores."""
    report = report or config.parent / REPORT
    measured = run_evaluation(read_settings(config), config, repeats, report, resume, restart, only)
    settings = read_settings(config)
    record(report.parent, Entry(report=measured, note=note))
    show_report(measured)
    warn_never_right(settings, report.parent)
    typer.echo(f"\nFull report: {report}")


@app.command()
def approve(config: ConfigOption = CONFIG, report: ReportOption = None) -> None:
    """Make the last `eval` the baseline that later versions are compared with."""
    report = report or config.parent / REPORT
    settings = read_settings(config)
    measured = read_report(report, f"There is no report at {report}. Run `shipsafe eval` first.")
    unfinished = report.with_name("unfinished.json")
    if unfinished.exists() and unfinished.stat().st_mtime > report.stat().st_mtime:
        raise stop(
            f"Not approved: the last run did not finish, and the one before it is from {measured.created:%d %b %Y, %H:%M}. "
            "Run `shipsafe eval --resume` first."
        )
    current = read_current(settings)
    changed = current and measured.version and current.id != measured.version.id
    if changed or measured.agent != settings.agent or measured.cases_id != read_cases_id(settings):
        raise stop("The agent or the test cases changed after that report. Run `shipsafe eval` again.")
    too_low = below_minimum(measured, settings.gate)
    if too_low:
        raise stop("Not approved: " + "; ".join(too_low) + ".")
    show_report(measured)
    save_baseline(settings, measured)
    typer.echo(f"\nApproved the run from {measured.created:%d %b %Y, %H:%M} as the baseline: {settings.baseline}")


@app.command()
def gate(
    config: ConfigOption = CONFIG,
    repeats: RepeatsOption = None,
    report: ReportOption = None,
    resume: ResumeOption = False,
    restart: RestartOption = False,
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
    measured = run_evaluation(settings, config, repeats, report, resume, restart)
    try:
        verdict = judge(measured, baseline, settings.gate)
    except NotComparable as e:
        record(report.parent, Entry(report=measured, note=note))
        raise stop(f"{e} Run `shipsafe eval`, then `shipsafe approve`.")
    record(report.parent, Entry(report=measured, note=note, verdict=verdict))
    warn_never_right(settings, report.parent)

    show_comparison(baseline, measured, "baseline", "now")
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
    if verdict.evidence:
        typer.echo("")
        for line in verdict.evidence.summary():
            typer.echo(line)
    for note in verdict.notes:
        typer.echo(f"\nNote: {note}")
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
    baseline = read_baseline(settings)
    history = read_history(settings, folder, baseline)
    try:
        page = render(settings, read_cases_id(settings), baseline, history)
    except ValueError as e:
        raise stop(str(e))
    out = folder / "dashboard.html"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(page, encoding="utf-8")
    typer.echo(f"Dashboard: {out}")
    if show:
        webbrowser.open(out.resolve().as_uri())


NO_FILES = "shipsafe.yaml does not say which files the agent is made of. List them under `files`."


@app.command()
def versions(config: ConfigOption = CONFIG, report: ReportOption = None) -> None:
    """List every version of the agent that was tested."""
    settings = read_settings(config)
    current = read_current(settings)
    if current is None:
        raise stop(NO_FILES)
    baseline = read_baseline(settings)
    tested = tested_versions(read_history(settings, (report or config.parent / REPORT).parent, baseline))
    cases_id = read_cases_id(settings)
    for item in tested:
        marks = []
        if baseline and baseline.version and baseline.version.id == item.version.id:
            marks.append("approved")
        if current.id == item.version.id:
            marks.append("current files")
        run = item.best_run(cases_id)
        verdict = "" if not run or not run.verdict else "passed" if run.verdict.passed else "blocked"
        typer.echo(
            f"{item.name:<4} {item.version.id}  {item.entries[0].report.created:%d %b %Y}  {verdict:<7}  "
            f"{item.note or 'no note'}{'  [' + ', '.join(marks) + ']' if marks else ''}"
        )
        scores = [f"{name.replace('_', ' ')} {value:.0%}" for name, value in run.report.scores.items()] if run else []
        typer.echo(f"     {', '.join(scores) or 'not tested on all of the current cases'}")
    if all(item.version.id != current.id for item in tested):
        typer.echo(f"     {current.id}  The current files have not been tested. Run `shipsafe eval` or `shipsafe gate`.")
    warn_never_right(settings, (report or config.parent / REPORT).parent)


@app.command()
def compare(
    old: Annotated[str, typer.Argument(help="A version, such as v1.")],
    new: Annotated[str, typer.Argument(help="Another version. Leave out for the current files.")] = "current",
    config: ConfigOption = CONFIG,
    report: ReportOption = None,
) -> None:
    """Show what changed between two versions, and how their scores moved."""
    settings = read_settings(config)
    current = read_current(settings)
    if current is None:
        raise stop(NO_FILES)
    tested = tested_versions(read_history(settings, (report or config.parent / REPORT).parent, read_baseline(settings)))
    first = pick(old, tested)
    if new == "current":
        second = next((item for item in tested if item.version.id == current.id), None)
    else:
        second = pick(new, tested)
    after = second.version if second else current
    typer.echo(f"{first.name} ({first.version.id}) -> {second.name if second else 'current files'} ({after.id})\n")
    for line in diff(first.version, after) or ["The files and settings are the same."]:
        typer.secho(line, fg={"+": typer.colors.GREEN, "-": typer.colors.RED}.get(line[:1]))

    cases_id = read_cases_id(settings)
    before, now = first.best_run(cases_id), second.best_run(cases_id) if second else None
    if not before or not now:
        typer.echo("\nThe scores can't be compared: both versions must be tested on all of the current cases.")
        return
    show_comparison(before.report, now.report, first.name, second.name)
    evidence = compare_cases(before.report, now.report)
    for title, ids in (("got worse", evidence.worse), ("got better", evidence.better)):
        if ids:
            typer.echo(f"\nCases that {title}: {', '.join(ids)}")
    typer.echo("")
    for line in evidence.summary()[1:]:
        typer.echo(line)
    if before.report.repeats != now.report.repeats:
        typer.echo(f"\nRuns of each case: {before.report.repeats} and {now.report.repeats}, so small changes may be chance.")


@app.command()
def rollback(
    to: Annotated[str, typer.Argument(help="The version to bring back, such as v1.")],
    config: ConfigOption = CONFIG,
    report: ReportOption = None,
    yes: Annotated[bool, typer.Option("--yes", help="Don't ask for confirmation.")] = False,
) -> None:
    """Put the agent's files back to an earlier version, and make that version the baseline."""
    settings = read_settings(config)
    current = read_current(settings)
    if current is None:
        raise stop(NO_FILES)
    folder = (report or config.parent / REPORT).parent
    baseline = read_baseline(settings)
    tested = tested_versions(read_history(settings, folder, baseline))
    target = pick(to, tested)

    changes = changed_files(current, target.version)
    words = {"changed": "change", "added": "bring back", "removed": "delete"}
    for path, change in changes.items():
        typer.echo(f"  {words[change]} {path}")
    if not changes:
        typer.echo(f"The files are already those of {target.name}.")
    elif not yes and not typer.confirm(f"Go back to {target.name}?"):
        raise typer.Exit(2)
    else:
        if all(item.version.id != current.id for item in tested):
            # These files are in no tested version, so this would be the only copy.
            backup = folder / "replaced" / f"{datetime.now():%Y%m%d-%H%M%S}.json"
            backup.parent.mkdir(parents=True, exist_ok=True)
            backup.write_text(current.model_dump_json(indent=2), encoding="utf-8")
            typer.echo(f"The files you had were never tested. They are saved in {backup}")
        try:
            restore(settings.root, current, target.version)
        except (OSError, ValueError) as e:
            raise stop(f"Could not put the files back. {e}")
        typer.echo(f"The files are those of {target.name} again.")
    # ShipSafe can't change these: they may be set in a terminal, in .env or on a server.
    for name, (now, before) in changed_settings(current, target.version).items():
        if before == "(not recorded)":
            typer.echo(f"{name} was not recorded for {target.name}. It is still {now}.")
        else:
            typer.echo(f"Change {name} yourself, from {now} to {before}. Until then, this is not {target.name}.")

    if baseline and baseline.version and baseline.version.id == target.version.id:
        typer.echo("It was already the baseline.")
        return
    run = target.best_run(read_cases_id(settings))
    if run is None or below_minimum(run.report, settings.gate):
        why = "was not tested on all of the current cases" if run is None else "is below the current minimum scores"
        typer.echo(f"The baseline is unchanged, because {target.name} {why}. Run `shipsafe eval`, then `shipsafe approve`.")
        return
    save_baseline(settings, run.report)
    typer.echo(f"{target.name} is the baseline again.")


@app.command()
def init(
    folder: Annotated[Path, typer.Argument(help="Where to put ShipSafe's files.")] = Path("evals"),
    workflow: Annotated[bool, typer.Option(help="Add a GitHub Actions workflow that gates pull requests.")] = True,
) -> None:
    """Set ShipSafe up in your project: a config, example test cases and an adapter to fill in."""
    files = plan(folder, workflow)
    for path, text in files.items():
        shown = relpath(path)
        if path.exists():
            typer.echo(f"  kept     {shown}, which already exists")
            continue
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8", newline="\n")
        typer.echo(f"  created  {shown}")
    if ignore_reports(folder):
        typer.echo(f"  updated  {relpath(folder / '.gitignore')}, to leave out reports/")
    if workflow and not find_repository(folder.resolve()):
        typer.echo("\nNo GitHub workflow: this folder is not in a Git repository.")
    config = Path(relpath(folder / "shipsafe.yaml")).as_posix()
    typer.echo(f"""
Next:
  1. Connect your agent in {Path(relpath(folder / "shipsafe_adapter.py")).as_posix()}.
  2. Replace the example questions in {Path(relpath(folder / "cases.yaml")).as_posix()} with your own.
  3. Run `shipsafe eval --config {config}`, and approve a good run with `shipsafe approve --config {config}`.
  4. Commit the files, including baseline.json, and add your model's API key as a GitHub secret.""")
