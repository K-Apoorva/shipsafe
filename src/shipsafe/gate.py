"""Decides whether a new version may be released, by comparing it with the approved one."""

from pydantic import BaseModel, ConfigDict, Field, field_validator

from shipsafe.scoring import SCORES, Report
from shipsafe.stats import Evidence, compare_cases

# Scores are fractions such as 14/15, so equal values can differ in the last digit.
TINY = 1e-9


class Limits(BaseModel):
    """The `gate` section of shipsafe.yaml."""

    model_config = ConfigDict(extra="forbid")

    # Lowest score allowed, whatever the baseline says.
    minimum: dict[str, float] = Field(default_factory=dict)
    # How far each score may fall below the baseline. 0.05 means five percentage points.
    max_drop: float = Field(default=0.05, ge=0)
    # How many times the baseline's time and cost are allowed. None turns the check off.
    max_times_slower: float | None = Field(default=None, gt=0)
    max_times_cost: float | None = Field(default=None, gt=0)

    @field_validator("minimum")
    @classmethod
    def known_scores(cls, minimum):
        unknown = set(minimum) - set(SCORES)
        if unknown:
            raise ValueError(f"unknown scores {sorted(unknown)}; choose from {sorted(SCORES)}")
        return minimum


class BrokenCase(BaseModel):
    """A case that passes less often than it did in the baseline."""

    id: str
    question: str
    score: str
    before: float
    now: float
    answer: str  # one answer that failed
    note: str  # how its list differs from the expected one, if it is a list


class Verdict(BaseModel):
    reasons: list[str]  # why it is blocked; empty when it passes
    broken: list[BrokenCase]
    notes: list[str] = Field(default_factory=list)  # what could not be compared, and why
    evidence: Evidence | None = None  # None in verdicts saved before it was added

    @property
    def passed(self) -> bool:
        return not self.reasons


class NotComparable(Exception):
    """The baseline was measured on something else, so comparing would mislead."""


def below_minimum(report: Report, limits: Limits) -> list[str]:
    return [
        f"{name} is {report.scores[name]:.0%}, below the minimum of {lowest:.0%}"
        for name, lowest in limits.minimum.items()
        if name in report.scores and report.scores[name] < lowest - TINY
    ]


def critical_failures(report: Report) -> list[str]:
    """Critical cases block on any failure, whatever the averages and the baseline say."""
    return [
        f"critical case {case.id} was wrong in {len(case.failures)} of {len(case.all_runs)} run(s)"
        for case in report.cases
        if case.critical and case.failures
    ]


def find_broken(report: Report, baseline: Report) -> list[BrokenCase]:
    before = {case.id: case for case in baseline.cases}
    broken = []
    for case in report.cases:
        for name in case.score_names:
            was, now = before[case.id].rate(name), case.rate(name)
            if now < was - TINY:
                runs = case.other_wordings if name == "rewording" else case.runs
                failed = next(run for run, passed in zip(runs, case.passes(name)) if not passed)
                broken.append(
                    BrokenCase(
                        id=case.id,
                        question=getattr(failed, "question", case.question),
                        score=name,
                        before=was,
                        now=now,
                        answer=failed.result.answer,
                        note=failed.note,
                    )
                )
    return broken


def judge(report: Report, baseline: Report, limits: Limits) -> Verdict:
    if report.agent != baseline.agent:
        raise NotComparable(f"The baseline is for {baseline.agent}, not {report.agent}.")
    if report.cases_id != baseline.cases_id:
        raise NotComparable("The test cases have changed since the baseline was approved.")

    reasons = critical_failures(report)
    reasons += below_minimum(report, limits)
    notes = []
    for name, now in report.scores.items():
        was = baseline.scores.get(name)
        if was is None:
            continue
        if name == "consistency" and report.repeats != baseline.repeats:
            # Being right 3 times in 3 is harder than once in 1, so the two can't be compared.
            notes.append(
                f"consistency was not compared with the baseline: it ran each case {baseline.repeats} time(s), "
                f"and this run {report.repeats}"
            )
            continue
        if now < was - limits.max_drop - TINY:
            reasons.append(f"{name} fell from {was:.0%} to {now:.0%}; the most allowed is {limits.max_drop:.0%}")

    if limits.max_times_slower and report.median_seconds > baseline.median_seconds * limits.max_times_slower:
        reasons.append(f"median time rose from {baseline.median_seconds:.1f} s to {report.median_seconds:.1f} s")
    if limits.max_times_cost and baseline.cost_per_answer_usd is not None:
        now, was = report.cost_per_answer_usd, baseline.cost_per_answer_usd
        if now is None:
            reasons.append("the cost is no longer known")
        elif now > was * limits.max_times_cost:
            reasons.append(f"cost per answer rose from ${was:.5f} to ${now:.5f}")
    return Verdict(
        reasons=reasons, broken=find_broken(report, baseline), notes=notes, evidence=compare_cases(baseline, report)
    )
