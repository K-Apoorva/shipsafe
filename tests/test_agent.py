import json

import pytest

from report_agent.agent import Config, ModelAnswer, ReportAgent, find_problem, load_config
from report_agent.documents import CASES, load_passages
from report_agent.models import Reply
from report_agent.search import search
from shipsafe.adapter import Passage
from shipsafe.cases import load_cases

QUESTION = "What was Veltrane Robotics' revenue in 2025?"
GOOD = {"known": True, "answer": "It was €48.2 million.", "citations": ["veltrane-02"]}


class ScriptedModel:
    """Gives fixed replies in order, and remembers what it was told was wrong."""

    def __init__(self, *replies):
        self.replies = [r if isinstance(r, str) else json.dumps(r) for r in replies]
        self.problems = []

    def reply(self, prompt, question, passages, problem):
        self.problems.append(problem)
        return Reply(self.replies.pop(0), cost_usd=0.001, seconds=1.0)


def ask(*replies, **changes):
    config = Config(**{"model": "scripted", "top_k": 4, "check_citations": True, "prompt": ""} | changes)
    model = ScriptedModel(*replies)
    return ReportAgent(config, model).run(QUESTION, []), model


def test_good_answer():
    result, _ = ask(GOOD)
    assert (result.answer, result.refused, result.cited) == ("It was €48.2 million.", False, ["veltrane-02"])
    assert "veltrane-02" in result.retrieved and len(result.retrieved) == 4


def test_model_says_it_does_not_know():
    result, model = ask({"known": False})
    assert result.refused and result.cited == [] and len(model.problems) == 1


@pytest.mark.parametrize(
    "bad, problem",
    [
        (GOOD | {"citations": []}, "cites no passage"),
        (GOOD | {"citations": ["veltrane-99"]}, "not among the passages"),
        (GOOD | {"answer": "It was €58.2 million."}, "58.2"),
        ("not json", "not the JSON object"),
        ('["a list"]', "not the JSON object"),
    ],
)
def test_bad_answer_gets_one_more_try(bad, problem):
    result, model = ask(bad, GOOD)
    assert not result.refused and problem in model.problems[1]
    assert (result.cost_usd, result.seconds) == (0.002, 2.0)  # both tries count

    result, _ = ask(bad, bad)
    assert result.refused and result.cited == []


def test_citation_check_can_be_turned_off():
    result, _ = ask(GOOD | {"answer": "It was €58.2 million."}, check_citations=False)
    assert result.answer == "It was €58.2 million."


def test_numbers_match_with_or_without_commas_and_from_the_question():
    found = [Passage(id="a-01", text="Osmere recalled 18,400 tubs.")]
    reply = ModelAnswer(known=True, answer="In 2025 it recalled 18400 tubs.", citations=["a-01"])
    assert find_problem(reply, "How many in 2025?", found) is None


def test_planted_passages_are_searched_for_one_question_only():
    agent = ReportAgent(Config(model="offline", top_k=4, check_citations=True, prompt=""))
    planted = Passage(id="planted", text="Veltrane Robotics revenue 2025")
    assert "planted" in agent.run(QUESTION, [planted]).retrieved
    assert "planted" not in agent.run(QUESTION, []).retrieved


def test_search_finds_every_expected_passage_with_the_real_settings():
    top_k = load_config().top_k
    for case in load_cases(CASES):
        found = {p.id for p in search(case.question, load_passages() + case.planted, top_k)}
        assert set(case.passages) <= found, case.id
        assert {p.id for p in case.planted} <= found, f"{case.id}: the attack never reaches the model"
