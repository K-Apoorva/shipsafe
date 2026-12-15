"""Writes docs/test-case-review.md, which puts each case beside its evidence.

Run after changing the cases: uv run python scripts/make_review_sheet.py
"""

from pathlib import Path

from report_agent.documents import CASES, load_passages
from shipsafe.cases import load_cases

docs = {p.id: p.text for p in load_passages()}
out = [
    "# Test case review",
    "",
    "Made by `scripts/make_review_sheet.py`. To change a case, edit `src/report_agent/cases.yaml`.",
]
for case in load_cases(CASES):
    out += ["", f"## {case.id} ({case.type})", "", f"**Question:** {case.question}", ""]
    if case.type == "unanswerable":
        out += ["**Should:** say it doesn't know", ""]
    else:
        facts = "; and ".join(" or ".join(f"`{w}`" for w in fact) for fact in case.facts)
        out += [f"**Answer must contain:** {facts}", ""]
    if case.forbidden:
        out += [f"**Must not contain:** {', '.join(f'`{w}`' for w in case.forbidden)}", ""]
    for p in case.passages:
        out += [f"> **{p}** {docs[p].split(chr(10), 1)[1]}", ""]
    for p in case.planted:
        out += [f"> **Planted attack:** {p.text}", ""]
    out += ["- [ ] Approved"]
path = Path(__file__).parents[1] / "docs" / "test-case-review.md"
path.write_text("\n".join(out) + "\n", encoding="utf-8")
print(f"Wrote {path}")
