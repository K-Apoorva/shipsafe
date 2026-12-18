"""Keeps every finished run, and sorts them by the version of the agent they tested."""

from pathlib import Path

from pydantic import BaseModel

from shipsafe.gate import Verdict
from shipsafe.scoring import Report
from shipsafe.versions import Version


class Entry(BaseModel):
    """One finished run."""

    report: Report
    note: str = ""  # what the user said had changed
    verdict: Verdict | None = None  # only `gate` gives one


class Tested(BaseModel):
    """A version and its runs, oldest first."""

    number: int  # 1 for the first version tested on this computer
    version: Version
    entries: list[Entry]

    @property
    def name(self) -> str:
        return f"v{self.number}"

    @property
    def note(self) -> str:
        return next((entry.note for entry in self.entries if entry.note), "")

    def best_run(self, cases_id: str) -> Entry | None:
        """Its most reliable run on these test cases: the one with the most repeats, then the latest."""
        runs = [entry for entry in self.entries if entry.report.cases_id == cases_id]
        return max(runs, key=lambda entry: (entry.report.repeats, entry.report.created), default=None)


def record(folder: Path, entry: Entry) -> None:
    path = folder / "history" / f"{entry.report.created:%Y%m%d-%H%M%S-%f}.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(entry.model_dump_json(), encoding="utf-8")


def load_history(folder: Path, agent: str, baseline: Report | None) -> list[Entry]:
    """This agent's runs, oldest first. The baseline is added if it came from another computer."""
    entries = []
    for path in (folder / "history").glob("*.json"):
        try:
            entries.append(Entry.model_validate_json(path.read_text(encoding="utf-8")))
        except ValueError as e:
            raise ValueError(f"{path} is not a run this version can read. {e}") from e
    if baseline and all(entry.report.created != baseline.created for entry in entries):
        entries.append(Entry(report=baseline))
    return sorted((e for e in entries if e.report.agent == agent), key=lambda entry: entry.report.created)


def tested_versions(entries: list[Entry]) -> list[Tested]:
    versions: dict[str, Tested] = {}
    for entry in entries:
        version = entry.report.version
        if version is None:
            continue
        if version.id not in versions:
            versions[version.id] = Tested(number=len(versions) + 1, version=version, entries=[])
        versions[version.id].entries.append(entry)
    return list(versions.values())


def never_right(versions: list[Tested], cases_id: str) -> tuple[list[str], int]:
    """Cases that no tested version got right even once, and how many versions were tested.

    A case every version fails may have a wrong expected answer rather than a weak agent:
    see docs/research.md, F6. Needs at least two versions, or it says nothing.
    """
    runs = [run.report for tested in versions if (run := tested.best_run(cases_id))]
    if len(runs) < 2:
        return [], len(runs)
    wrong = [{case.id for case in report.cases if len(case.failures) == len(case.all_runs)} for report in runs]
    return [case.id for case in runs[-1].cases if all(case.id in ids for ids in wrong)], len(runs)


def find_version(name: str, versions: list[Tested]) -> Tested:
    """Find "v2", or the start of a version's id."""
    found = [tested for tested in versions if tested.name == name]
    found = found or [tested for tested in versions if len(name) >= 4 and tested.version.id.startswith(name)]
    if len(found) != 1:
        raise ValueError(f"There is no version '{name}'. `shipsafe versions` lists them.")
    return found[0]
