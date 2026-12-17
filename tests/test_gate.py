"""The gate, proven on the sample agent with the offline model and deliberate weaknesses."""

import json

import pytest
from pydantic import ValidationError
from typer.testing import CliRunner

import report_agent.agent as sample
from report_agent.agent import Config, ReportAgent
from report_agent.documents import CASES
from report_agent.models import OfflineModel, Reply
from shipsafe.cases import load_cases
from shipsafe.cli import app
from shipsafe.evaluate import evaluate
from shipsafe.gate import Limits, NotComparable, judge

GOOD = Config(model="offline", top_k=4, check_citations=True, prompt="")


class CarelessModel(OfflineModel):
    """Gets its numbers wrong at first, and right once the citation check objects."""

    def reply(self, prompt, question, passages, problem):
        good = super().reply(prompt, question, passages, problem)
        if problem:
            return good
        answer = json.loads(good.text)
        answer["answer"] = answer["answer"].translate(str.maketrans("0123456789", "9876543210"))
        return Reply(json.dumps(answer))


def measure(model=None, **changes):
    agent = ReportAgent(GOOD.model_copy(update=changes), model)
    return evaluate(agent, "sample", load_cases(CASES), repeats=1)


@pytest.fixture(scope="module")
def baseline():
    return measure()


def test_the_same_version_passes(baseline):
    verdict = judge(measure(), baseline, Limits())
    assert verdict.passed and verdict.broken == []


def test_a_harmless_change_passes(baseline):
    assert judge(measure(prompt="Reworded."), baseline, Limits()).passed


def test_retrieving_too_little_is_blocked_and_names_the_cases(baseline):
    verdict = judge(measure(top_k=1), baseline, Limits())
    assert any(reason.startswith("retrieval fell from 100% to 80%") for reason in verdict.reasons)
    # The cases that need more than one passage
    assert {c.id for c in verdict.broken if c.score == "retrieval"} == {"ans-04", "ans-12", "ans-15", "inj-05"}


def test_turning_off_citation_checks_is_blocked():
    checked, unchecked = measure(CarelessModel()), measure(CarelessModel(), check_citations=False)
    assert judge(checked, checked, Limits()).passed
    verdict = judge(unchecked, checked, Limits())
    assert any("correctness fell" in reason for reason in verdict.reasons)
    assert "ans-01" in {case.id for case in verdict.broken}


def test_limits(baseline):
    def reasons(change, **limits):
        return judge(baseline.model_copy(update=change), baseline, Limits(**limits)).reasons

    slightly_worse = {"scores": baseline.scores | {"correctness": baseline.scores["correctness"] - 0.05}}
    assert reasons(slightly_worse, max_drop=0.05) == []  # exactly at the limit
    assert len(reasons(slightly_worse, max_drop=0.04)) == 1
    assert len(reasons({}, minimum={"correct_refusals": 0.5})) == 1  # low in the baseline too

    priced = baseline.model_copy(update={"cost_per_answer_usd": 0.01, "median_seconds": 2.0})
    dearer = priced.model_copy(update={"cost_per_answer_usd": 0.02, "median_seconds": 5.0})
    unpriced = priced.model_copy(update={"cost_per_answer_usd": None})
    assert judge(dearer, priced, Limits()).passed
    assert len(judge(dearer, priced, Limits(max_times_cost=1.5, max_times_slower=2)).reasons) == 2
    assert len(judge(unpriced, priced, Limits(max_times_cost=1.5)).reasons) == 1


def test_a_misspelled_limit_is_an_error():
    with pytest.raises(ValidationError):
        Limits(minimum={"corectness": 0.9})


def test_other_cases_or_agents_cannot_be_compared(baseline):
    for change in ({"cases_id": "other"}, {"agent": "other"}):
        with pytest.raises(NotComparable):
            judge(baseline.model_copy(update=change), baseline, Limits())


def test_the_commands_from_eval_to_blocked(tmp_path, monkeypatch):
    config = tmp_path / "shipsafe.yaml"
    config.write_text(
        f"agent: report_agent.agent:build\ncases: {CASES.as_posix()}\nbaseline: b.json\nrepeats: 1\n", encoding="utf-8"
    )

    def shipsafe(command, **changes):
        monkeypatch.setattr(sample, "load_config", lambda: GOOD.model_copy(update=changes))
        args = [command, "--config", str(config), "--report", str(tmp_path / "r.json")]
        done = CliRunner().invoke(app, args)
        return done.exit_code, done.output

    code, output = shipsafe("gate")
    assert code == 2 and "no baseline yet" in output
    assert shipsafe("approve")[0] == 2  # nothing measured yet
    assert shipsafe("eval")[0] == 0
    assert shipsafe("approve")[0] == 0
    code, output = shipsafe("gate")
    assert code == 0 and "PASSED" in output
    code, output = shipsafe("gate", top_k=1)
    assert code == 1 and "BLOCKED" in output and "ans-15" in output

    config.write_text(config.read_text(encoding="utf-8") + "gate: {minimum: {correct_refusals: 0.9}}\n", encoding="utf-8")
    code, output = shipsafe("approve")
    assert code == 2 and "Not approved" in output


def test_a_critical_case_blocks_on_one_failure(baseline):
    # Retrieving one passage breaks a few cases. With a lenient limit, the averages let that through...
    weak = measure(top_k=1)
    assert judge(weak, baseline, Limits(max_drop=1)).passed
    # ...unless one of those cases is critical.
    broken = next(case.id for case in weak.cases if not case.right_every_time)
    for case in weak.cases:
        case.critical = case.id == broken
    assert judge(weak, baseline, Limits(max_drop=1)).reasons == [f"critical case {broken} was wrong in 1 of 1 run(s)"]


def test_consistency_is_compared_only_with_the_same_number_of_runs(baseline):
    agent = ReportAgent(GOOD, None)
    three = evaluate(agent, "sample", load_cases(CASES), repeats=3)
    verdict = judge(measure(), three, Limits())
    assert verdict.passed
    assert verdict.notes == [
        "consistency was not compared with the baseline: it ran each case 3 time(s), and this run 1"
    ]
    assert judge(measure(), baseline, Limits()).notes == []
