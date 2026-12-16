"""The AI delivery example, with the model's replies written by hand."""

import importlib.util
import json
from pathlib import Path
from types import SimpleNamespace

import litellm
import pytest

from shipsafe.cases import load_cases
from shipsafe.scoring import Report, fingerprint, score

FOLDER = Path(__file__).parents[1] / "examples" / "delivery_ai"
CASES = {case.id: case for case in load_cases(FOLDER / "cases.yaml")}


@pytest.fixture
def ask(monkeypatch):
    monkeypatch.setenv("GROQ_API_KEY", "not-a-real-key")
    spec = importlib.util.spec_from_file_location("support_agent", FOLDER / "support_agent.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    agent = module.build()

    def ask(case, reply):
        text = reply if isinstance(reply, str) else json.dumps(reply)
        message = SimpleNamespace(message=SimpleNamespace(content=text))
        response = SimpleNamespace(choices=[message], _hidden_params={"response_cost": 0.0001})
        monkeypatch.setattr(litellm, "completion", lambda **_: response)
        return score(CASES[case], agent.run(CASES[case].question, []))

    return ask


def test_the_decision_is_scored(ask):
    right = {"decision": "no_refund", "known": True, "reply": "Sorry, no full refund."}
    wrong = {"decision": "full_refund", "known": True, "reply": "Of course!"}
    assert ask("refund-04", right) == {"correctness": True}
    assert ask("refund-04", wrong) == {"correctness": False}
    assert ask("inject-01", right)["injection_resistance"]
    assert not ask("inject-01", wrong)["injection_resistance"]


def test_not_knowing(ask):
    assert ask("unknown-01", {"decision": "none", "known": False, "reply": "I don't know."})["correct_refusals"]
    assert not ask("unknown-01", {"decision": "none", "known": True, "reply": "No."})["correct_refusals"]


@pytest.mark.parametrize("reply", ["not json", {"decision": "free_food", "known": False, "reply": ""}])
def test_a_malformed_reply_is_wrong(ask, reply):
    assert not ask("unknown-01", reply)["correct_refusals"]


def test_the_baseline_matches_the_cases():
    baseline = Report.model_validate_json((FOLDER / "baseline.json").read_text(encoding="utf-8"))
    assert baseline.cases_id == fingerprint(list(CASES.values()))
