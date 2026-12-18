"""Identifies a version of an agent by its files and settings, and can bring its files back."""

import json
import os
import re
import subprocess
from difflib import unified_diff
from hashlib import sha256
from pathlib import Path

from dotenv import dotenv_values
from pydantic import BaseModel


# Versions are saved in reports and baselines, which are committed, so they must not hold secrets.
SECRET_NAME = re.compile(r"(KEY|TOKEN|SECRET|PASSWORD|PASSWD|CREDENTIALS?)$", re.IGNORECASE)
SECRET_VALUE = re.compile(r"://[^/\s]*:[^/\s]*@")  # a password inside an address


class Version(BaseModel):
    id: str  # changes when any file or setting changes, and is the same on every computer
    files: dict[str, str]  # path from the root -> text
    environment: dict[str, str | None] = {}  # such as MODEL -> its value, or None if it is not set
    commit: str | None = None  # the Git commit it was tested at; "+" means with uncommitted changes


def read_environment(names: list[str], folders: list[Path]) -> dict[str, str | None]:
    """The settings the agent gets: from the environment, or else from the first .env that has them."""
    found: dict[str, str | None] = {}
    for folder in reversed(folders):
        found |= dotenv_values(folder / ".env")
    found |= os.environ
    values = {name: found.get(name) for name in sorted(names)}
    for name, value in values.items():
        if SECRET_NAME.search(name) or SECRET_VALUE.search(value or ""):
            raise ValueError(f"{name} can't be part of a version: it looks like a secret, and versions are saved")
    return values


def read_version(root: Path, patterns: list[str], environment: dict[str, str | None] | None = None) -> Version | None:
    """The agent's current version, or None if shipsafe.yaml lists neither files nor settings."""
    if not patterns and not environment:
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
    # Without settings, the id is the one that versions had before settings were part of them.
    content = json.dumps([files, environment] if environment else files)
    return Version(
        id=sha256(content.encode()).hexdigest()[:8],
        files=files,
        environment=environment or {},
        commit=git_commit(root, files),
    )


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


def changed_settings(old: Version, new: Version) -> dict[str, tuple[str, str]]:
    """Each setting that differs -> its value before and after."""

    def value(version: Version, name: str) -> str:
        if name not in version.environment:
            return "(not recorded)"
        found = version.environment[name]
        return "(not set)" if found is None else found

    names = sorted(old.environment.keys() | new.environment.keys())
    pairs = {name: (value(old, name), value(new, name)) for name in names}
    return {name: pair for name, pair in pairs.items() if pair[0] != pair[1]}


def diff(old: Version, new: Version) -> list[str]:
    lines = []
    if settings := changed_settings(old, new):
        lines += [f"--- settings ({old.id})", f"+++ settings ({new.id})"]
        for name, (before, after) in settings.items():
            lines += [f"-{name}={before}", f"+{name}={after}"]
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
