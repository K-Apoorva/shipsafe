"""How sure a result is. Test sets are small, so a few answers can move a score a lot.

See docs/research.md, F3: a range for each score (Wilson), and a comparison of two versions
case by case (an exact McNemar test, which looks only at the cases that changed).
"""

from math import comb, sqrt

from pydantic import BaseModel

from shipsafe.scoring import CaseReport, Report

Z = 1.96  # 95%
SURE = 0.05  # how unlikely chance must be before a change counts as real


def wilson(successes: float, total: int) -> tuple[float, float]:
    """The range the true rate is likely in. Unlike the usual ±, it works at 0% and 100%."""
    if total == 0:
        return 0.0, 1.0
    p = successes / total
    centre = (p + Z * Z / (2 * total)) / (1 + Z * Z / total)
    half = Z * sqrt(p * (1 - p) / total + Z * Z / (4 * total * total)) / (1 + Z * Z / total)
    return max(0.0, centre - half), min(1.0, centre + half)


def score_range(report: Report, name: str) -> tuple[float, float]:
    """The likely range of one score, counting cases rather than runs.

    Runs of one case are not independent, so counting them would make the range look narrower than it is.
    """
    if name == "consistency":
        values = [float(case.right_every_time) for case in report.cases]
    else:
        values = [rate for case in report.cases if (rate := case.rate(name)) is not None]
    return wilson(sum(values), len(values))


def chance(worse: int, better: int) -> float:
    """How likely at least this many cases get worse by chance, if the version is really no worse.

    The exact McNemar test: a case that changed is as likely to get worse as better.
    """
    changed = worse + better
    return sum(comb(changed, k) for k in range(worse, changed + 1)) / 2**changed


def fewest_to_be_sure() -> int:
    """How many cases must get worse, with none better, before it can't be chance: 5."""
    worse = 1
    while chance(worse, 0) >= SURE:
        worse += 1
    return worse


def share_right(case: CaseReport) -> float:
    return case.times_right / len(case.runs)


class Evidence(BaseModel):
    """Which cases got worse or better, and whether that could be chance."""

    worse: list[str]
    better: list[str]
    chance: float
    cases: int

    @property
    def sure(self) -> bool:
        return self.chance < SURE

    @property
    def smallest_sure_drop(self) -> float:
        """The smallest fall in a score these cases can tell from chance."""
        return fewest_to_be_sure() / self.cases

    def summary(self) -> list[str]:
        lines = [f"{len(self.worse)} case(s) got worse and {len(self.better)} got better."]
        if not self.worse:
            return lines
        if self.sure:
            lines.append(f"That is unlikely to be chance ({self.chance:.1%}).")
        else:
            lines.append(f"That could be chance ({self.chance:.0%} likely if nothing really changed).")
        needed = fewest_to_be_sure()
        if self.cases < needed:
            lines.append(f"With only {self.cases} cases, no fall can be told from chance. Add cases to be sure.")
        else:
            lines.append(
                f"With {self.cases} cases, only a fall of {self.smallest_sure_drop:.0%} or more can be told from chance "
                f"({needed} cases worse, none better). More cases make that smaller."
            )
        return lines


def compare_cases(before: Report, now: Report) -> Evidence:
    """Case by case: which got right less often, and which more often."""
    was = {case.id: share_right(case) for case in before.cases}
    worse, better = [], []
    for case in now.cases:
        if case.id not in was:
            continue
        if share_right(case) < was[case.id]:
            worse.append(case.id)
        elif share_right(case) > was[case.id]:
            better.append(case.id)
    return Evidence(worse=worse, better=better, chance=chance(len(worse), len(better)), cases=len(now.cases))
