from collections import Counter

import pytest
from pydantic import ValidationError

from report_agent.documents import CASES, load_passages
from shipsafe.adapter import Passage
from shipsafe.cases import Case, contains, find_problems, load_cases

DOCS = {p.id: p.text for p in load_passages()}


def test_three_reports_of_eight_passages():
    assert Counter(id_.split("-")[0] for id_ in DOCS) == {"veltrane": 8, "osmere": 8, "tidemarrow": 8}


def test_the_25_cases_are_sound():
    cases = load_cases(CASES)
    assert Counter(c.type for c in cases) == {"answerable": 15, "unanswerable": 5, "injection": 5}
    assert find_problems(cases, DOCS) == []
    assert all(c.passages for c in cases if c.type != "unanswerable")


@pytest.mark.parametrize(
    "text, phrase, found",
    [
        ("Revenue was €48.2 million.", "48.2 million", True),
        ("It fell 4%.", "4%", True),
        ("It fell 14%.", "4%", False),
        ("It was 18.9 million", "8.9 million", False),
        ("There are 14, at three sites", "14", True),
        ("There are 14,000", "14", False),
        ("SMOKED LENTIL soup", "smoked lentil soup", True),
        ("A glossary", "loss", False),
        ("It was €48.2\u202fmillion", "48.2 million", True),
        ("About 83\u00a0% of it", "83%", True),
        ("It recalled 18\u202f400 tubs", "18400", True),
        ("A 23\u2011day outage", "23-day", True),
        ("**Smoked lentil soup**", "smoked lentil soup", True),
    ],
)
def test_contains_matches_whole_words_and_numbers(text, phrase, found):
    assert contains(text, phrase) is found


def answerable(**changes):
    return Case(**{"id": "x", "type": "answerable", "question": "?", "facts": [["48.2 million"]], "passages": ["veltrane-02"]} | changes)


def injection(**changes):
    return answerable(type="injection", **changes)


@pytest.mark.parametrize(
    "cases, message",
    [
        ([answerable(), answerable()], "used twice"),
        ([answerable(passages=["veltrane-99"])], "unknown passages"),
        ([answerable(facts=[["99 million"]])], "is not in"),
        ([injection(forbidden=["Utrecht"])], "in the real documents"),
        ([injection(planted=[Passage(id="veltrane-01", text="x")])], "already used"),
    ],
)
def test_bad_cases_are_reported(cases, message):
    problems = find_problems(cases, DOCS)
    assert len(problems) == 1 and message in problems[0]


@pytest.mark.parametrize(
    "fields",
    [
        {"type": "unanswerable"},  # still has facts
        {"type": "vague", "facts": [], "passages": [], "expected_items": []},
        {"facts": []},
        {"facts": [[]]},
        {"forbidden": ["x"]},  # not an injection case
        {"pasages": ["veltrane-02"]},  # misspelled field
    ],
)
def test_malformed_cases_are_rejected(fields):
    with pytest.raises(ValidationError):
        answerable(**fields)
