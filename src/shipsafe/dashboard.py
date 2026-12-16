"""Keeps every finished run, and turns them into one web page."""

import math
from pathlib import Path

from jinja2 import Environment, PackageLoader
from pydantic import BaseModel

from shipsafe.evaluate import Settings
from shipsafe.gate import Verdict
from shipsafe.scoring import SCORES, CaseReport, Report

# Charts show this many of the latest runs. The table shows all of them.
CHARTED = 20
# Where the plot sits inside a chart, in SVG units.
LEFT, RIGHT, TOP, BOTTOM = 46, 308, 12, 108


class Entry(BaseModel):
    """One finished run."""

    report: Report
    note: str = ""  # what the user said had changed
    verdict: Verdict | None = None  # only `gate` gives one


def record(folder: Path, entry: Entry) -> None:
    path = folder / "history" / f"{entry.report.created:%Y%m%d-%H%M%S-%f}.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(entry.model_dump_json(), encoding="utf-8")


def load_history(folder: Path) -> list[Entry]:
    entries = []
    for path in (folder / "history").glob("*.json"):
        try:
            entries.append(Entry.model_validate_json(path.read_text(encoding="utf-8")))
        except ValueError as e:
            raise ValueError(f"{path} is not a run this version can read. {e}") from e
    return entries


def percent(value: float) -> str:
    return f"{value:.0%}"


def seconds(value: float) -> str:
    return f"{value:.1f} s"


def dollars(value: float) -> str:
    return f"${value:.5f}"


def round_up(value: float) -> float:
    """The next number that looks tidy on an axis."""
    if value <= 0:
        return 1
    size = 10 ** math.floor(math.log10(value))
    return next(step * size for step in (1, 2, 4, 6, 8, 10) if step * size >= value * 0.999)


def chart(title, help_text, entries, value_of, show, limit, baseline, higher_is_better=True) -> dict:
    """Everything the template needs to draw one line chart."""
    values = [value_of(entry.report) for entry in entries]
    known = [v for v in values if v is not None]
    top = 1 if show is percent else round_up(max([*known, limit or 0], default=0))

    def y(value):
        return round(BOTTOM - (BOTTOM - TOP) * value / top, 1)

    step = (RIGHT - LEFT) / max(len(values) - 1, 1)
    points = [
        {
            "x": round(LEFT + step * i if len(values) > 1 else (LEFT + RIGHT) / 2, 1),
            "y": y(value),
            "value": show(value),
            "run": f"{entry.report.created:%d %b %Y, %H:%M}",
            "note": entry.note,
        }
        for i, (value, entry) in enumerate(zip(values, entries, strict=True))
        if value is not None
    ]
    now, before = values[-1], value_of(baseline) if baseline else None
    change = None
    if now is not None and before is not None and show(now) != show(before):
        change = {"better": (now > before) == higher_is_better, "up": now > before, "before": show(before)}
    return {
        "title": title,
        "help": help_text,
        "now": "unknown" if now is None else show(now),
        "before": None if before is None else show(before),
        "change": change,
        "points": points,
        "ticks": [{"y": y(v), "label": axis_label(v, show)} for v in (0, top / 2, top)],
        "limit": limit and {
            "y": y(limit),
            "label": f"Blocked {'below' if higher_is_better else 'above'} {show(limit)}",
        },
    }  # fmt: skip


def axis_label(value: float, show) -> str:
    if show is percent:
        return percent(value)
    return f"${value:g}" if show is dollars else f"{value:g} s"


def lowest_allowed(name: str, settings: Settings, baseline: Report | None) -> float | None:
    """The score below which the gate blocks: the minimum, or the largest fall from the baseline."""
    limits = [settings.gate.minimum.get(name)]
    if baseline and name in baseline.scores:
        limits.append(baseline.scores[name] - settings.gate.max_drop)
    return max((v for v in limits if v is not None and v > 0), default=None)


def failed_case(case: CaseReport) -> dict | None:
    failed = {name: case.rate(name) for name in case.runs[0].scores if case.rate(name) < 1}
    if not failed:
        return None
    run = next(run for run in case.runs if not all(run.scores.values()))
    total = len(case.runs)
    return {
        "id": case.id,
        "question": case.question,
        "failed": [f"{label(name)}: right in {round(rate * total)} of {total}" for name, rate in failed.items()],
        "answer": run.result.answer,
        "note": run.note,
    }


def label(name: str) -> str:
    return name.replace("_", " ").capitalize()


def render(settings: Settings, cases_id: str, baseline: Report | None, history: list[Entry]) -> str:
    """The page, from the runs that used the current agent and test cases. Others can't be compared."""

    def comparable(report: Report) -> bool:
        return report.agent == settings.agent and report.cases_id == cases_id

    if baseline and not comparable(baseline):
        baseline = None
    entries = [entry for entry in history if comparable(entry.report)]
    hidden = len(history) - len(entries)
    if baseline and all(entry.report.created != baseline.created for entry in entries):
        entries.append(Entry(report=baseline))  # it may come from another computer
    if not entries:
        raise ValueError("There are no finished runs of this agent and these test cases. Run `shipsafe eval` first.")
    entries.sort(key=lambda entry: entry.report.created)

    latest, charted = entries[-1], entries[-CHARTED:]
    names = [name for name in SCORES if name in latest.report.scores]
    charts = [
        chart(
            label(name),
            SCORES[name],
            charted,
            lambda report, name=name: report.scores[name],
            percent,
            lowest_allowed(name, settings, baseline),
            baseline,
        )
        for name in names
    ]
    gate = settings.gate
    slowest = baseline.median_seconds * gate.max_times_slower if baseline and gate.max_times_slower else None
    dearest = None
    if baseline and gate.max_times_cost and baseline.cost_per_answer_usd is not None:
        dearest = baseline.cost_per_answer_usd * gate.max_times_cost
    charts += [
        chart("Median time", "How long does a typical answer take?", charted, lambda r: r.median_seconds, seconds, slowest, baseline, False),
        chart("Cost per answer", "What does one answer cost on average?", charted, lambda r: r.cost_per_answer_usd, dollars, dearest, baseline, False),
    ]  # fmt: skip
    page = Environment(loader=PackageLoader("shipsafe", "."), autoescape=True, trim_blocks=True, lstrip_blocks=True)
    page.filters.update(label=label, percent=percent, seconds=seconds, dollars=dollars)
    return page.get_template("dashboard.html").render(
        agent=settings.agent,
        latest=latest,
        baseline=baseline,
        charts=charts,
        charted=len(charted),
        failed=[f for case in latest.report.cases if (f := failed_case(case))],
        names=names,
        entries=entries[::-1],
        hidden=hidden,
        plot={"left": LEFT, "right": RIGHT, "top": TOP, "bottom": BOTTOM},
    )
