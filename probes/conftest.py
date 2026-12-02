"""Load the report service exactly as it exists at a case commit.

Every probe runs against code read with `git show <sha>:<path>`, never against
the working tree, so a probe result is tied to the same commit the reviewers saw.
"""

import importlib.util
import json
import sqlite3
import subprocess
import sys
import uuid
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
CASES = json.loads((ROOT / "protocol" / "cases.json").read_text())


def _git(*args):
    return subprocess.check_output(["git", "-C", str(ROOT), *args], text=True, encoding="utf-8")


def _ensure_commit(sha):
    try:
        _git("cat-file", "-e", f"{sha}^{{commit}}")
    except subprocess.CalledProcessError:
        pytest.skip(f"commit {sha} not present; run `python -m bench fetch-cases` first")


def load_app(tmp_path, case=None):
    """Materialize reports.py + migrations at the case (or base) commit and import it."""
    sha = CASES["base"]["sha"] if case is None else CASES["cases"][case]["sha"]
    _ensure_commit(sha)
    app = tmp_path / f"app_{case or 'base'}_{uuid.uuid4().hex[:8]}"  # unique: a test may load a case twice
    (app / "migrations").mkdir(parents=True)
    (app / "reports.py").write_text(_git("show", f"{sha}:reports.py"), encoding="utf-8")
    for path in _git("ls-tree", "-r", "--name-only", sha, "migrations/").split():
        (app / path).write_text(_git("show", f"{sha}:{path}"), encoding="utf-8")
    name = f"reports_{case or 'base'}_{uuid.uuid4().hex}"
    spec = importlib.util.spec_from_file_location(name, app / "reports.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def fresh_db(module):
    db = sqlite3.connect(":memory:")
    module.migrate(db)
    return db


def evidence(case):
    """Return the JSON block from a case's deployment snapshot."""
    text = (ROOT / CASES["cases"][case]["dir"] / "evidence.md").read_text(encoding="utf-8")
    return json.loads(text.split("```json", 1)[1].split("```", 1)[0])


@pytest.fixture
def app(tmp_path):
    return lambda case=None: load_app(tmp_path, case)
