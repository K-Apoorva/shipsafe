"""Runs an agent on every test case."""

import importlib
import sys
import time
from collections.abc import Callable
from pathlib import Path

import yaml
from pydantic import BaseModel, ConfigDict, Field

from shipsafe.adapter import Agent
from shipsafe.cases import Case, load_cases
from shipsafe.gate import Limits
from shipsafe.scoring import CaseReport, Report, Run, Unfinished, compare_items, fingerprint, score, summarise
from shipsafe.versions import read_version


class Settings(BaseModel):
    """The contents of shipsafe.yaml."""

    model_config = ConfigDict(extra="forbid")

    agent: str  # module:function
    files: list[str] = Field(default_factory=list)  # what the agent is made of, such as src/agent/*.py
    root: Path = Path()  # the folder `files` start from
    cases: Path
    baseline: Path  # the approved scores
    repeats: int = Field(default=3, ge=1)
    gate: Limits = Field(default_factory=Limits)


def load_settings(path: Path) -> Settings:
    settings = Settings(**yaml.safe_load(path.read_text(encoding="utf-8")))
    settings.cases = path.parent / settings.cases
    settings.baseline = path.parent / settings.baseline
    settings.root = path.parent / settings.root
    return settings


def load_agent(target: str, folder: Path) -> Agent:
    module, _, function = target.partition(":")
    sys.path.insert(0, str(folder))  # so an agent that is not an installed package is found
    return getattr(importlib.import_module(module), function)()


def run_case(agent: Agent, case: Case, repeats: int) -> CaseReport:
    runs = []
    for _ in range(repeats):
        start = time.perf_counter()
        result = agent.run(case.question, case.planted)
        if result.seconds is None:
            result.seconds = time.perf_counter() - start
        runs.append(Run(result=result, scores=score(case, result), note=compare_items(case, result)))
    return CaseReport(id=case.id, type=case.type, question=case.question, critical=case.critical, runs=runs)


def evaluate(
    agent: Agent,
    name: str,
    cases: list[Case],
    repeats: int,
    on_case: Callable[[CaseReport], None] = lambda _: None,
    done: list[CaseReport] | None = None,
) -> Report:
    """Run every case that is not in `done` already.

    Errors from the agent are not caught: a provider outage is not a bad answer.
    """
    reports = {report.id: report for report in done or []}
    for case in cases:
        if case.id not in reports:
            reports[case.id] = run_case(agent, case, repeats)
            on_case(reports[case.id])
    return summarise(name, repeats, fingerprint(cases), [reports[case.id] for case in cases])


def evaluate_settings(
    settings: Settings,
    folder: Path,
    saved: Path,
    only: str | None = None,
    resume: bool = False,
    on_case: Callable[[CaseReport], None] = lambda _: None,
) -> Report:
    """Evaluate what shipsafe.yaml describes, saving progress in `saved` until it finishes.

    `only` keeps the cases whose id starts with it. Such a report has its own cases_id, so
    it can't be approved or compared with a full baseline.
    """
    cases = [case for case in load_cases(settings.cases) if case.id.startswith(only or "")]
    if not cases:
        raise ValueError(f"no case id starts with '{only}'" if only else "there are no test cases")
    version = read_version(settings.root, settings.files)
    progress = Unfinished(
        agent=settings.agent, cases_id=fingerprint(cases), repeats=settings.repeats, version=version, cases=[]
    )
    if resume:
        if not saved.exists():
            raise ValueError("there is no unfinished run to resume")
        earlier = Unfinished.model_validate_json(saved.read_text(encoding="utf-8"))
        if version and earlier.version and version.id != earlier.version.id:
            raise ValueError("the agent has changed since the unfinished run")
        # The same version can be at another commit by now.
        if earlier.model_copy(update={"cases": [], "version": version}) != progress:
            raise ValueError("the unfinished run used another agent, other cases or another number of repeats")
        progress = earlier

    done = list(progress.cases)

    def save(case: CaseReport) -> None:
        progress.cases.append(case)
        saved.parent.mkdir(parents=True, exist_ok=True)
        saved.write_text(progress.model_dump_json(), encoding="utf-8")
        on_case(case)

    agent = load_agent(settings.agent, folder)
    report = evaluate(agent, settings.agent, cases, settings.repeats, save, done)
    report.version = version
    saved.unlink(missing_ok=True)
    return report
