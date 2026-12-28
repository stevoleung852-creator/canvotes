#!/usr/bin/env python3
"""After a refresh, put back data files where only the date of checking moved.

    python3 -I tools/keep_unchanged.py

Every file published is downloaded again by everyone's app, so a new date alone isn't worth it. Once a week the new
date is kept, because the app shows when each list was last checked. Compares with the last commit.
"""
import datetime
import json
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = "CanVotes/Resources/Data"
STAMPS = {"fetched", "built", "checked"}
WEEK = datetime.timedelta(days=7)


def git(*args):
    return subprocess.run(["git", "-C", str(ROOT), *args], check=True, capture_output=True).stdout


def split(value, stamps):
    """The value without its dates of checking, which are added to `stamps`."""
    if isinstance(value, dict):
        stamps += [v[:10] for k, v in value.items() if k in STAMPS and isinstance(v, str)]
        return {k: split(v, stamps) for k, v in value.items() if not (k in STAMPS and isinstance(v, str))}
    if isinstance(value, list):
        return [split(v, stamps) for v in value]
    return value


def main():
    for name in git("diff", "--name-only", "--", DATA).decode().split("\n"):
        if not name.endswith(".json") or not (ROOT / name).exists():
            continue
        before, after = [], []
        same = split(json.loads(git("show", f"HEAD:{name}")), before) == split(json.loads((ROOT / name).read_bytes()), after)
        if not same:
            print(f"{Path(name).name}: new data")
        elif before and datetime.date.fromisoformat(max(after)) - datetime.date.fromisoformat(max(before)) >= WEEK:
            print(f"{Path(name).name}: nothing new, date moved on")
        else:
            git("checkout", "--", name)
            print(f"{Path(name).name}: nothing new")


if __name__ == "__main__":
    main()
