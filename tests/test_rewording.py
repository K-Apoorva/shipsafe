"""Other wordings of a question: research finding F5."""

import pytest
from pydantic import ValidationError

from shipsafe.adapter import AgentResult
from shipsafe.cases import Case
from shipsafe.dashboard import failed_case
from shipsafe.cli import show_report
from shipsafe.evaluate import evaluate
from shipsafe.gate import Limits, judge
from shipsafe.scoring import fingerprint
from shipsafe.stats import compare_cases, score_range, wilson

REFUND = {"id": "r", "type": "answerable", "question": "How long do refunds take?", "facts": [["5 days"]]}
WORDINGS = ["When do I get my money back?", "Refund time?"]
CASE = Case(**REFUND, other_wordings=WORDINGS)
PLAIN = Case(**REFUND | {"id": "p"})


class Agent:
    """Wrong only on the questions it is given."""

    def __init__(self, *wrong):
        self.wrong = wrong
        self.asked = []

    def run(self, question, extra_passages):
        self.asked.append(question)
        return AgentResult(answer="No idea" if question in self.wrong else "5 days", seconds=1, cost_usd=0.01)


def measure(*wrong, cases=(CASE, PLAIN), repeats=2):
    return evaluate(Agent(*wrong), "x", list(cases), repeats)


def test_each_other_wording_is_asked_once():
    agent = Agent()
    evaluate(agent, "x", [CASE], repeats=3)
    assert agent.asked == [CASE.question] * 3 + WORDINGS


def test_one_wrong_wording_fails_the_case_but_leaves_the_other_scores():
    report = measure(WORDINGS[1])
    assert report.scores == {"correctness": 1, "consistency": 1, "rewording": 0}
    assert report.cases[0].rate("rewording") == 0.5
    # Only the case that has other wordings counts
    assert score_range(report, "rewording") == wilson(0, 1)


def test_no_score_without_other_wordings():
    assert "rewording" not in measure(cases=[PLAIN]).scores


def test_the_gate_blocks_and_shows_the_wording_that_failed():
    verdict = judge(measure(WORDINGS[1]), measure(), Limits())
    assert verdict.reasons == ["rewording fell from 100% to 0%; the most allowed is 5%"]
    [broken] = verdict.broken
    assert (broken.question, broken.before, broken.now) == (WORDINGS[1], 1, 0.5)
    assert verdict.evidence.worse == ["r"]
    assert compare_cases(measure(WORDINGS[1]), measure()).better == ["r"]


def test_a_critical_case_must_be_right_in_every_wording():
    critical = CASE.model_copy(update={"critical": True})
    report = measure(WORDINGS[0], cases=[critical])
    assert "critical case r was wrong in 1 of 4 run(s)" in judge(report, report, Limits()).reasons


def test_a_failure_shows_how_it_was_asked(capsys):
    report = measure(WORDINGS[0])
    show_report(report)
    shown = capsys.readouterr().out
    assert "rewording 1/2" in shown and f"asked as:  {WORDINGS[0]}" in shown
    assert failed_case(report.cases[0])["asked_as"] == WORDINGS[0]
    assert failed_case(measure(CASE.question).cases[0])["asked_as"] == ""


def test_old_baselines_stay_valid_until_wordings_are_added():
    # The id this case had before other wordings existed
    assert fingerprint([PLAIN]) == "8c5d1984913f5e07"
    assert fingerprint([CASE]) != fingerprint([Case(**REFUND)])


@pytest.mark.parametrize("wordings", [[""], ["how long do  refunds take?"], ["A?", "a?"]])
def test_wordings_must_differ(wordings):
    with pytest.raises(ValidationError, match="different question"):
        Case(**REFUND, other_wordings=wordings)
