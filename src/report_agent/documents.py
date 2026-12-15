"""Loads the company reports and splits them into passages."""

import re
from pathlib import Path

from shipsafe.adapter import Passage

DOCUMENTS = Path(__file__).parent / "documents"
CASES = Path(__file__).parent / "cases.yaml"

# A passage starts with a heading such as "## [veltrane-02] Revenue".
HEADING = re.compile(r"^## \[([a-z]+-\d{2})\] (.+)$", re.MULTILINE)


def load_passages(folder: Path = DOCUMENTS) -> list[Passage]:
    passages = []
    for path in sorted(folder.glob("*.md")):
        text = path.read_text(encoding="utf-8")
        company = text.splitlines()[0].removeprefix("# ")
        parts = HEADING.split(text)[1:]  # id, title, body, id, title, body, ...
        for id_, title, body in zip(parts[::3], parts[1::3], parts[2::3]):
            # The company and title stay in the passage so search can match on them.
            passages.append(Passage(id=id_, text=f"{company}: {title}\n{body.strip()}"))
    return passages
