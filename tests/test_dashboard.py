from datetime import timedelta

import pytest
from typer.testing import CliRunner

import report_agent.agent as sample
from report_agent.agent import Config
from report_agent.documents import CASES
from shipsafe.adapter import AgentResult
from shipsafe.cli import app
from shipsafe.dashboard import lowest_allowed, render, round_up
from shipsafe.evaluate import Settings
from shipsafe.gate import Limits, Verdict
from shipsafe.history import Entry, load_history, record
from shipsafe.scoring import CaseReport, Run, summarise

SETTINGS = Settings(agent="a:b", cases="c", baseline="b", gate=Limits(minimum={"correctness": 0.5}, max_drop=0.1, max_times_cost=2))


def report(right=True, answer="fine", cost=0.001, agent="a:b", days=0):
    result = AgentResult(answer=answer, cost_usd=cost, seconds=1)
    run = Run(result=result, scores={"correctness": right})
    made = summarise(agent, 1, "id", [CaseReport(id="x-1", type="answerable", question="Why?", runs=[run])])
    made.created += timedelta(days=days)
    return made


def test_blocked_run_shows_reasons_and_failed_cases():
    verdict = Verdict(reasons=["correctness is 0%"], broken=[])
    blocked = Entry(report=report(False, "bad answer", days=1), note="new prompt", verdict=verdict)
    page = render(SETTINGS, "id", report(), [Entry(report=report()), blocked])
    for text in ("Blocked", "correctness is 0%", "bad answer", "new prompt", "right in 0 of 1", "Blocked below 90%"):
        assert text in page
    assert "Blocked above $0.00200" in page
    assert "Scores over 2 runs" in page


def test_text_from_the_agent_cannot_run_as_code():
    attack = "<script>alert(1)</script>"
    page = render(SETTINGS, "id", None, [Entry(report=report(False, attack), note=f"'\"{attack}")])
    assert attack not in page and "&lt;script&gt;" in page


def test_other_agents_and_cases_are_left_out():
    page = render(SETTINGS, "id", None, [Entry(report=report()), Entry(report=report(agent="other:b"))])
    assert "1 other run is not shown" in page
    with pytest.raises(ValueError, match="no finished runs"):
        render(SETTINGS, "new id", None, [Entry(report=report())])


def test_unknown_cost():
    assert "unknown" in render(SETTINGS, "id", report(), [Entry(report=report(cost=None, days=1))])


def test_lowest_allowed_is_the_stricter_limit():
    assert lowest_allowed("correctness", SETTINGS, None) == 0.5
    assert lowest_allowed("correctness", SETTINGS, report()) == 0.9
    assert lowest_allowed("retrieval", SETTINGS, None) is None


@pytest.mark.parametrize(("value", "top"), [(0, 1), (0.00027, 0.0004), (1, 1), (23.8, 40), (95, 100)])
def test_round_up(value, top):
    assert round_up(value) == pytest.approx(top)


def test_history_round_trip(tmp_path):
    entry = Entry(report=report(), note="n", verdict=Verdict(reasons=[], broken=[]))
    record(tmp_path, entry)
    assert load_history(tmp_path, "a:b", None) == [entry]
    assert load_history(tmp_path, "other:b", None) == []
    assert len(load_history(tmp_path, "a:b", report(days=1))) == 2  # a baseline from another computer
    (tmp_path / "history" / "bad.json").write_text("{}")
    with pytest.raises(ValueError, match="bad.json"):
        load_history(tmp_path, "a:b", None)


def test_the_command(tmp_path, monkeypatch):
    config = tmp_path / "shipsafe.yaml"
    config.write_text(
        f"{{agent: 'report_agent.agent:build', cases: '{CASES.as_posix()}', baseline: b.json, repeats: 1}}", encoding="utf-8"
    )

    def shipsafe(*args, top_k=4):
        good = Config(model="offline", top_k=top_k, check_citations=True, prompt="")
        monkeypatch.setattr(sample, "load_config", lambda: good)
        return CliRunner().invoke(app, [*args, "--config", str(config)]).exit_code

    assert shipsafe("dashboard") == 2
    assert [shipsafe("eval"), shipsafe("approve")] == [0, 0]
    assert shipsafe("gate", "--note", "fewer passages", top_k=1) == 1
    assert shipsafe("dashboard") == 0
    page = (tmp_path / "reports" / "dashboard.html").read_text(encoding="utf-8")
    assert "fewer passages" in page and "This run is the approved baseline" not in page and "Baseline" in page
