"""How sure a result is."""

import pytest

from shipsafe.adapter import AgentResult
from shipsafe.scoring import CaseReport, Run, summarise
from shipsafe.stats import chance, compare_cases, fewest_to_be_sure, score_range, wilson


def report(rights: list[list[bool]]):
    """A report with one case per list, and one run per answer in it."""
    cases = [
        CaseReport(
            id=f"c{i}",
            type="answerable",
            question="?",
            runs=[Run(result=AgentResult(answer="", seconds=1), scores={"correctness": right}) for right in runs],
        )
        for i, runs in enumerate(rights)
    ]
    return summarise("x", len(rights[0]), "id", cases)


def test_wilson_matches_known_values():
    assert wilson(25, 25) == pytest.approx((0.8668, 1.0), abs=1e-4)  # 25 of 25 right: likely above 87%
    assert wilson(0, 25)[0] == 0 and wilson(0, 25)[1] == pytest.approx(0.1332, abs=1e-4)
    low, high = wilson(10, 20)
    assert low == pytest.approx(0.2993, abs=1e-4) and high == pytest.approx(0.7007, abs=1e-4)
    assert wilson(0, 0) == (0, 1)


def test_ranges_count_cases_not_runs():
    # Three runs of 10 cases are 10 pieces of evidence, not 30
    three_runs = report([[True] * 3] * 10)
    one_run = report([[True]] * 10)
    assert score_range(three_runs, "correctness") == score_range(one_run, "correctness")
    flaky = report([[True, True, False]] * 10)
    assert score_range(flaky, "consistency") == wilson(0, 10)


def test_chance_is_the_exact_mcnemar_test():
    assert chance(0, 0) == 1
    assert chance(1, 0) == 0.5
    assert chance(5, 0) == pytest.approx(1 / 32)
    assert chance(3, 1) == pytest.approx(5 / 16)  # 4 changed: 3 or 4 of them worse
    assert fewest_to_be_sure() == 5


def test_compare_cases():
    before = report([[True, True]] * 25)
    two_worse = report([[True, False], [False, False]] + [[True, True]] * 23)
    evidence = compare_cases(before, two_worse)
    assert evidence.worse == ["c0", "c1"] and evidence.better == []
    assert not evidence.sure and evidence.smallest_sure_drop == pytest.approx(0.2)
    assert "could be chance" in " ".join(evidence.summary())

    five_worse = report([[False, False]] * 5 + [[True, True]] * 20)
    assert compare_cases(before, five_worse).sure
    assert compare_cases(before, before).summary() == ["0 case(s) got worse and 0 got better."]


def test_too_few_cases_to_be_sure():
    evidence = compare_cases(report([[True]] * 4), report([[False]] + [[True]] * 3))
    assert evidence.summary()[-1] == "With only 4 cases, no fall can be told from chance. Add cases to be sure."
