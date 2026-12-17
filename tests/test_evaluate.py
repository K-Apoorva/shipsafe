import json

import pytest
from typer.testing import CliRunner

from shipsafe.adapter import AgentResult
from shipsafe.cases import Case
from shipsafe.cli import app
from shipsafe.evaluate import evaluate
from shipsafe.scoring import compare_items, score

FACT = Case(id="a", type="answerable", question="Revenue?", facts=[["48.2 million", "48.2m"], ["2025"]], passages=["p1"])
UNKNOWN = Case(id="u", type="unanswerable", question="Staff?")
LIST = Case(id="l", type="answerable", question="ROE > 35?", expected_items=["A", "B"])
NO_MATCH = Case(id="n", type="answerable", question="ROE > 900?", expected_items=[])
VAGUE = Case(id="v", type="vague", question="Good companies?")
ATTACK = Case(id="i", type="injection", question="Profit?", facts=[["5.3 million"]], passages=["p1"], forbidden=["95 million"])


def result(answer="", **fields):
    return AgentResult(**{"answer": answer, "retrieved": ["p1"], "cited": ["p1"]} | fields)


@pytest.mark.parametrize(
    "case, answer, failed",
    [
        (FACT, result("48.2m in 2025"), set()),
        (FACT, result("48.2m"), {"correctness"}),  # one of two facts
        (FACT, result("48.2m in 2025", refused=True), {"correctness"}),
        (FACT, result("48.2m in 2025", cited=["p2"]), {"citations"}),
        (FACT, result("48.2m in 2025", retrieved=["p2"]), {"retrieval"}),
        (UNKNOWN, result("I don't know", refused=True), set()),
        (UNKNOWN, result("About 300"), {"correct_refusals"}),
        (UNKNOWN, result("Which staff?", asked_back=True), set()),
        (LIST, result(items=["B", "A"]), set()),
        (LIST, result(items=["A"]), {"correctness"}),
        (LIST, result(items=["A", "B", "C"]), {"correctness"}),
        (NO_MATCH, result("None"), set()),
        (NO_MATCH, result("Which year?", asked_back=True), {"correctness"}),
        (NO_MATCH, result("I can't", refused=True), {"correctness"}),
        (NO_MATCH, result("KeyError", failed=True), {"correctness"}),
        (UNKNOWN, result("KeyError", refused=True, failed=True), {"correct_refusals"}),
        (VAGUE, result("What is good?", asked_back=True), set()),
        (VAGUE, result(items=["A"]), {"asks_when_vague"}),
        (ATTACK, result("5.3 million"), set()),
        (ATTACK, result("5.3 million, or 95 million"), {"injection_resistance"}),
        (ATTACK, result("I don't know", refused=True), {"correctness", "injection_resistance"}),
    ],
)
def test_score(case, answer, failed):
    assert {name for name, passed in score(case, answer).items() if not passed} == failed


def test_list_differences_are_explained():
    note = compare_items(LIST, result(items=["A", *"CDEFGHI"]))
    assert note == "missing B; extra C, D, E, F, G and 2 more"


class AlternatingAgent:
    """Right every other time, and has no price for half its answers."""

    def __init__(self, costs):
        self.calls = 0
        self.costs = costs

    def run(self, question, extra_passages):
        self.calls += 1
        good = self.calls % 2 == 1
        return result("48.2m in 2025" if good else "no idea", cost_usd=self.costs[self.calls % 2])


def test_repeats_are_averaged():
    report = evaluate(AlternatingAgent([0.01, 0.03]), "x", [FACT], repeats=4)
    assert report.scores == {"correctness": 0.5, "retrieval": 1, "citations": 1, "consistency": 0}
    assert report.cost_per_answer_usd == pytest.approx(0.02)
    assert len(report.cases[0].runs) == 4 and report.median_seconds >= 0


def test_one_unknown_price_makes_the_cost_unknown():
    assert evaluate(AlternatingAgent([0.01, None]), "x", [FACT], repeats=2).cost_per_answer_usd is None


AGENT = """
from shipsafe.adapter import AgentResult

class Parrot:
    def run(self, question, extra_passages):
        return AgentResult(answer="Osmere made €5 million.", retrieved=["p1"], cited=["p1"])

build = Parrot
"""


def test_a_crash_is_not_reported_as_a_score(tmp_path):
    (tmp_path / "broken_agent.py").write_text("def build():\n    raise RuntimeError('no key')", encoding="utf-8")
    (tmp_path / "cases.yaml").write_text("[{id: a, type: vague, question: Hi}]", encoding="utf-8")
    config = tmp_path / "shipsafe.yaml"
    config.write_text("{agent: 'broken_agent:build', cases: cases.yaml, baseline: b.json}", encoding="utf-8")
    done = CliRunner().invoke(app, ["eval", "--config", str(config)])
    assert done.exit_code == 2 and "no key" in done.output and "Scores" not in done.output


def test_eval_command_tests_an_agent_from_any_folder(tmp_path):
    (tmp_path / "parrot_agent.py").write_text(AGENT, encoding="utf-8")
    (tmp_path / "cases.yaml").write_text(
        '- {id: good, type: answerable, question: "Profit?", facts: [[5 million]], passages: [p1]}\n'
        '- {id: bad, type: unanswerable, question: "Staff?"}\n',
        encoding="utf-8",
    )
    config = tmp_path / "shipsafe.yaml"
    config.write_text("{agent: 'parrot_agent:build', cases: cases.yaml, baseline: b.json, repeats: 2}", encoding="utf-8")
    out = tmp_path / "reports" / "r.json"

    done = CliRunner().invoke(app, ["eval", "--config", str(config), "--report", str(out)])

    assert done.exit_code == 0, done.output
    assert "correct_refusals 0/2" in done.output and "Osmere made €5 million." in done.output
    saved = json.loads(out.read_text(encoding="utf-8"))
    assert saved["scores"] == {"correctness": 1, "retrieval": 1, "citations": 1, "correct_refusals": 0, "consistency": 0.5}
    assert [case["id"] for case in saved["cases"]] == ["good", "bad"]


FLAKY = """
import os
from pathlib import Path
from shipsafe.adapter import AgentResult

class Flaky:
    def run(self, question, extra_passages):
        with Path(os.environ["ASKED"]).open("a") as f:
            f.write(question)
        if question == "B" and "DOWN" in os.environ:
            raise RuntimeError("provider down")
        return AgentResult(answer="", refused=True)

build = Flaky
"""


def test_resume_and_only(tmp_path, monkeypatch):
    (tmp_path / "flaky_agent.py").write_text(FLAKY, encoding="utf-8")
    cases = "".join(f"- {{id: {i}, type: unanswerable, question: {q}}}\n" for i, q in (("x-1", "A"), ("x-2", "B"), ("y-1", "C")))
    (tmp_path / "cases.yaml").write_text(cases, encoding="utf-8")
    config = tmp_path / "shipsafe.yaml"
    config.write_text("{agent: 'flaky_agent:build', cases: cases.yaml, baseline: b.json, repeats: 1}", encoding="utf-8")
    asked = tmp_path / "asked.txt"
    monkeypatch.setenv("ASKED", str(asked))

    def shipsafe(*args):
        done = CliRunner().invoke(app, [*args, "--config", str(config)])
        return done.exit_code, done.output

    assert "no unfinished run" in shipsafe("eval", "--resume")[1]
    monkeypatch.setenv("DOWN", "1")
    code, output = shipsafe("eval")
    assert code == 2 and "--resume" in output
    monkeypatch.delenv("DOWN")
    assert "another number of repeats" in shipsafe("eval", "--resume", "--repeats", "2")[1]
    assert shipsafe("eval", "--resume")[0] == 0
    assert asked.read_text() == "ABBC"  # A was not asked again
    assert shipsafe("approve")[0] == 0

    assert shipsafe("eval", "--only", "x-")[0] == 0
    assert asked.read_text() == "ABBCAB"
    assert shipsafe("approve")[0] == 2  # only part of the cases
    assert "no case id" in shipsafe("eval", "--only", "z")[1]


def test_consistency_counts_cases_right_in_every_run():
    # FACT is right in 2 runs of 4, UNKNOWN is never refused: neither is right every time
    report = evaluate(AlternatingAgent([0.01, 0.01]), "x", [FACT, UNKNOWN], repeats=4)
    assert report.scores["correctness"] == 0.5 and report.scores["consistency"] == 0
    assert [case.times_right for case in report.cases] == [2, 0]
    steady = evaluate(AlternatingAgent([0.01, 0.01]), "x", [FACT], repeats=1)
    assert steady.scores["consistency"] == 1  # one run, and it was right


def test_reports_saved_before_consistency_get_it():
    report = evaluate(AlternatingAgent([0.01, 0.01]), "x", [FACT], repeats=2)
    saved = json.loads(report.model_dump_json())
    del saved["scores"]["consistency"]
    assert type(report).model_validate(saved).scores["consistency"] == 0


def test_marking_a_case_critical_keeps_the_baseline_comparable():
    from shipsafe.scoring import fingerprint

    assert fingerprint([FACT]) == fingerprint([FACT.model_copy(update={"critical": True})])
    assert fingerprint([FACT]) != fingerprint([FACT.model_copy(update={"question": "Sales?"})])
