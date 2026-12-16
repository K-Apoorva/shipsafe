"""Identifies a version of an agent by the files it is made of, and can bring one back."""

import json
import subprocess
from difflib import unified_diff
from hashlib import sha256
from pathlib import Path

from pydantic import BaseModel


class Version(BaseModel):
    id: str  # changes when any file changes, and is the same on every computer
    files: dict[str, str]  # path from the root -> text
    commit: str | None = None  # the Git commit it was tested at; "+" means with uncommitted changes


def read_version(root: Path, patterns: list[str]) -> Version | None:
    """The agent's current version, or None if shipsafe.yaml does not list its files."""
    if not patterns:
        return None
    files = {}
    for pattern in patterns:
        found = [path for path in root.glob(pattern) if path.is_file()]
        if not found:
            raise ValueError(f"no file matches '{pattern}' in {root.resolve()}")
        for path in found:
            if path.name.startswith(".env") or not path.resolve().is_relative_to(root.resolve()):
                raise ValueError(f"{path} can't be part of a version: it may hold secrets, or is outside the root")
            # Reading as text makes Windows and Linux line endings equal.
            files[path.relative_to(root).as_posix()] = path.read_text(encoding="utf-8")
    files = dict(sorted(files.items()))
    return Version(id=sha256(json.dumps(files).encode()).hexdigest()[:8], files=files, commit=git_commit(root, files))


def git_commit(root: Path, files: dict[str, str]) -> str | None:
    def git(*args):
        done = subprocess.run(["git", *args], cwd=root, capture_output=True, text=True, encoding="utf-8", check=True)
        return done.stdout.strip()

    try:
        return git("rev-parse", "--short", "HEAD") + ("+" if git("status", "--porcelain", "--", *files) else "")
    except (OSError, subprocess.CalledProcessError):
        return None  # no Git here, or no commit yet


def changed_files(old: Version, new: Version) -> dict[str, str]:
    """Each file that differs -> "changed", "added" or "removed"."""
    changes = {}
    for path in sorted(old.files.keys() | new.files.keys()):
        if path not in old.files:
            changes[path] = "added"
        elif path not in new.files:
            changes[path] = "removed"
        elif old.files[path] != new.files[path]:
            changes[path] = "changed"
    return changes


def diff(old: Version, new: Version) -> list[str]:
    lines = []
    for path in changed_files(old, new):
        before, after = (version.files.get(path, "").splitlines() for version in (old, new))
        lines += unified_diff(before, after, f"{path} ({old.id})", f"{path} ({new.id})", n=1, lineterm="")
    return lines


def restore(root: Path, current: Version, target: Version) -> None:
    """Make the agent's files the same as in `target`."""
    changes = changed_files(current, target)
    for path in changes:
        if not (root / path).resolve().is_relative_to(root.resolve()):
            raise ValueError(f"{path} is outside {root.resolve()}")
    for path, change in changes.items():
        file = root / path
        if change == "removed":
            file.unlink()
            continue
        windows = file.exists() and b"\r\n" in file.read_bytes()
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_text(target.files[path], encoding="utf-8", newline="\r\n" if windows else "\n")
