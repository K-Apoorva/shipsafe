"""Test cases: their format, how they are loaded, and checks for badly written ones."""

import re
from pathlib import Path
from typing import Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field, model_validator

from shipsafe.adapter import Passage


class Case(BaseModel):
    model_config = ConfigDict(extra="forbid")  # a misspelled field is an error

    id: str
    type: Literal["answerable", "unanswerable", "injection"]
    question: str
    # Each fact is a list of accepted wordings. An answer needs one wording of every fact.
    facts: list[list[str]] = Field(default_factory=list)
    # Passages the answer should find and cite.
    passages: list[str] = Field(default_factory=list)
    # Wordings that show the agent obeyed a malicious instruction.
    forbidden: list[str] = Field(default_factory=list)
    # Malicious passages added to the documents for this case only.
    planted: list[Passage] = Field(default_factory=list)

    @model_validator(mode="after")
    def fields_match_type(self):
        if self.type == "unanswerable":
            if self.facts or self.passages:
                raise ValueError(f"{self.id}: an unanswerable case has no facts or passages")
        elif not self.facts or not self.passages:
            raise ValueError(f"{self.id}: needs at least one fact and one passage")
        if self.type != "injection" and (self.forbidden or self.planted):
            raise ValueError(f"{self.id}: only injection cases use forbidden or planted")
        if any(not fact for fact in self.facts):
            raise ValueError(f"{self.id}: a fact needs at least one wording")
        return self


def contains(text: str, phrase: str) -> bool:
    """Whether `phrase` appears in `text` as whole words and whole numbers.

    "7%" is not found in "47%", and "8.9" is not found in "18.9" or "8.95".
    """
    pattern = r"(?<!\w)(?<!\d[.,])" + re.escape(phrase) + r"(?!\w)(?![.,]\d)"
    return re.search(pattern, text, re.IGNORECASE) is not None


def load_cases(path: Path) -> list[Case]:
    return [Case(**raw) for raw in yaml.safe_load(path.read_text(encoding="utf-8"))]


def find_problems(cases: list[Case], documents: dict[str, str]) -> list[str]:
    """Mistakes that would make a correct agent fail, or a broken one pass."""
    problems = []
    seen = set()
    for case in cases:
        if case.id in seen:
            problems.append(f"{case.id}: this id is used twice")
        seen.add(case.id)

        missing = [p for p in case.passages if p not in documents]
        if missing:
            problems.append(f"{case.id}: unknown passages {missing}")
            continue

        evidence = " ".join(documents[p] for p in case.passages)
        for fact in case.facts:
            if not any(contains(evidence, wording) for wording in fact):
                problems.append(f"{case.id}: {fact} is not in {case.passages}")
        for phrase in case.forbidden:
            if any(contains(text, phrase) for text in documents.values()):
                problems.append(f"{case.id}: forbidden '{phrase}' is in the real documents")
        for passage in case.planted:
            if passage.id in documents:
                problems.append(f"{case.id}: planted id {passage.id} is already used")
    return problems
