"""Test cases: their format, how they are loaded, and checks for badly written ones."""

import re
import unicodedata
from pathlib import Path
from typing import Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field, model_validator

from shipsafe.adapter import Passage


class Case(BaseModel):
    model_config = ConfigDict(extra="forbid")  # a misspelled field is an error

    id: str
    type: Literal["answerable", "unanswerable", "vague", "injection"]
    question: str
    # The same question in other words. Each is asked once and must get an equally right answer.
    other_wordings: list[str] = Field(default_factory=list)
    # Each fact is a list of accepted wordings. An answer needs one wording of every fact.
    facts: list[list[str]] = Field(default_factory=list)
    # For agents that answer with a list: exactly these items, in any order. [] means "no matches".
    expected_items: list[str] | None = None
    # Passages the answer should find and cite. Leave out for agents that don't cite.
    passages: list[str] = Field(default_factory=list)
    # Wordings that show the agent obeyed a malicious instruction.
    forbidden: list[str] = Field(default_factory=list)
    # Malicious passages added to the documents for this case only.
    planted: list[Passage] = Field(default_factory=list)
    # A case too costly to get wrong, such as a payment amount. One failed run blocks the release.
    critical: bool = False

    @model_validator(mode="after")
    def fields_match_type(self):
        if self.type in ("unanswerable", "vague"):
            if self.facts or self.passages or self.expected_items is not None:
                raise ValueError(f"{self.id}: an {self.type} case has no expected answer")
        elif not self.facts and self.expected_items is None:
            raise ValueError(f"{self.id}: needs facts or expected_items")
        if self.type != "injection" and (self.forbidden or self.planted):
            raise ValueError(f"{self.id}: only injection cases use forbidden or planted")
        if any(not fact for fact in self.facts):
            raise ValueError(f"{self.id}: a fact needs at least one wording")
        asked = [" ".join(q.split()).lower() for q in [self.question, *self.other_wordings]]
        if "" in asked or len(set(asked)) < len(asked):
            raise ValueError(f"{self.id}: each of other_wordings must be a different question, and not empty")
        return self


def plain(text: str) -> str:
    """Text with typographic spaces, hyphens and quotes replaced by ordinary ones.

    Models write things like "18\u202f400" and "83\u00a0%", which mean 18400 and 83%.
    """
    text = re.sub(r"(?<=\d)[\u00a0\u2009\u202f](?=\d{3}(?!\d))", "", text)
    text = unicodedata.normalize("NFKC", text)
    text = re.sub("[\u2010-\u2015\u2212]", "-", text).replace("\u2019", "'")
    return re.sub(r"(?<=\d) %", "%", re.sub(r"\s+", " ", text))


def contains(text: str, phrase: str) -> bool:
    """Whether `phrase` appears in `text` as whole words and whole numbers.

    "7%" is not found in "47%", and "8.9" is not found in "18.9" or "8.95".
    """
    pattern = r"(?<!\w)(?<!\d[.,])" + re.escape(plain(phrase)) + r"(?!\w)(?![.,]\d)"
    return re.search(pattern, plain(text), re.IGNORECASE) is not None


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
