# hotdocs-criterion: sha256:6e0be6d59c9d56ad171a6a9a9310975a78ac7ce7be10453709871464efea2eae
"""CS-FACT-005: a misread correction applies on build; withdrawing it and
marking the statement not a fact removes the claim's support."""

import importlib.util
import json
import os
import stat
import sys
from pathlib import Path

import pytest


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _find_repo_root():
    starts = []
    for name in ("claim_identity", "discrepancy_task", "correction_ledger"):
        try:
            mod = __import__(name)
            starts.append(Path(mod.__file__).resolve())
        except Exception:
            pass
    starts.append(Path(__file__).resolve())
    starts.append(Path.cwd().resolve())
    for start in starts:
        for p in [start] + list(start.parents):
            if p.name == "gen" and (p / "build-task").is_dir():
                return p.parent
            if (p / "gen" / "build-task").is_dir():
                return p
    return None


def _load_gen(repo_root, slug):
    module_name = slug.replace("-", "_")
    base = Path(repo_root) / "gen" / slug
    flat = base / (module_name + ".py")
    path = flat if flat.is_file() else base / module_name / "__init__.py"
    return load_module(str(path), module_name)


REPLY = {
    "type": "result",
    "is_error": False,
    "structured_output": {
        "facts": [
            {
                "kind": "attribute",
                "entity_type": "project",
                "entity_name": "Alpha",
                "attribute": "cost",
                "value": "2000",
                "value_type": "integer",
                "quote": "Project Alpha costs 2000",
                "confidence": 0.9,
            }
        ],
        "groups": [],
        "links": [],
    },
}

MBOX = (
    "From a@x.org Mon Mar  4 10:00:00 2024\n"
    "From: Ada <a@x.org>\n"
    "Subject: Projects\n"
    "Message-ID: <m1@x.org>\n"
    "Date: Mon, 04 Mar 2024 10:00:00 +0000\n"
    "Content-Type: text/plain; charset=utf-8\n"
    "\n"
    "Project Alpha costs 2000. Mina owns the Lighthouse project.\n"
    "\n"
)

CONFIG = (
    "[model]\n"
    "provider = \"anthropic\"\n"
    "\n"
    "[extract]\n"
    "passes = 1\n"
)


def _write_script(path):
    source = (
        "#!" + sys.executable + "\n"
        "import sys\n"
        "try:\n"
        "    sys.stdin.read()\n"
        "except Exception:\n"
        "    pass\n"
        "sys.stdout.write(" + repr(json.dumps(REPLY)) + ")\n"
        "sys.exit(0)\n"
    )
    path.write_text(source, encoding="utf-8")
    os.chmod(str(path), os.stat(str(path)).st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)


def _rows(db_path, sql, params=()):
    import duckdb

    con = duckdb.connect(str(db_path), read_only=True)
    try:
        cur = con.execute(sql, list(params))
        cols = [d[0] for d in cur.description]
        return [dict(zip(cols, r)) for r in cur.fetchall()]
    finally:
        con.close()


def _tables(db_path):
    rows = _rows(
        db_path,
        "SELECT table_name FROM information_schema.tables WHERE table_schema = 'main'",
    )
    return {r["table_name"] for r in rows}


def test_cs_fact_005_misread_then_not_a_fact(tmp_path, monkeypatch, capsys):
    import discrepancy_task

    dmt = os.path.join(os.path.dirname(sys.executable), "dmt")
    if not os.path.isfile(dmt):
        pytest.fail("the real dmt command is missing: " + dmt)

    repo_root = _find_repo_root()
    assert repo_root is not None, "cannot find the repository's gen/build-task"

    ws = tmp_path.resolve() / "ws"
    (ws / "sources").mkdir(parents=True)
    (ws / "factpull.toml").write_text(CONFIG, encoding="utf-8")
    (ws / "sources" / "box.mbox").write_text(MBOX, encoding="utf-8")
    script = tmp_path.resolve() / "fake_claude.py"
    _write_script(script)

    monkeypatch.setenv("FACTPULL_CLAUDE", str(script))
    monkeypatch.setenv("FACTPULL_DMT", dmt)
    monkeypatch.chdir(str(ws))

    build_task = _load_gen(repo_root, "build-task")
    fp_config = _load_gen(repo_root, "fp-config")

    def build():
        capsys.readouterr()
        rc = build_task.main(["build", "--workspace", str(ws)], repo_root=str(repo_root))
        out = capsys.readouterr()
        assert (0 if rc is None else rc) == 0, "build failed: " + out.out + out.err
        return out.out

    def correct(*args):
        capsys.readouterr()
        rc = discrepancy_task.main(
            ["correct"] + list(args) + ["--workspace", str(ws)], repo_root=str(repo_root)
        )
        out = capsys.readouterr()
        assert rc == 0, "correct failed: " + out.out + out.err
        return out.out

    build()

    cfg = fp_config.load_config(str(ws))
    db_path = Path(str(field(field(cfg, "output"), "duckdb_path")))
    if not db_path.is_absolute():
        db_path = ws / db_path
    assert db_path.is_file()

    # Misread correction, then build.
    correct("Alpha", "cost", "2500", "--misread", "--note", "it says 2500")
    build()

    projects = _rows(db_path, "SELECT * FROM project WHERE name = 'Alpha'")
    assert len(projects) == 1
    cost = projects[0]["cost"]
    assert cost is not None and float(str(cost)) == 2500

    claims = _rows(
        db_path,
        "SELECT * FROM claim WHERE entity_name = 'Alpha' AND subject = 'cost'",
    )
    assert len(claims) == 1
    assert claims[0]["current_value"] == "2500"

    observations = _rows(
        db_path,
        "SELECT * FROM observation WHERE entity_name = 'Alpha' AND attribute = 'cost'",
    )
    assert observations, "no observation of the claim"
    for obs in observations:
        assert obs["value"] == "2500"
        assert obs["stated_value"] == "2000"

    corrections = _rows(db_path, "SELECT * FROM correction")
    assert len(corrections) == 1
    assert corrections[0]["verb"] == "misread"
    assert corrections[0]["status"] == "applied"
    correction_id = corrections[0]["correction_id"]

    # Withdraw it, mark the statement not a fact, then build.
    correct("--withdraw", correction_id, "--note", "undo")
    correct("Alpha", "cost", "--not-a-fact", "--note", "an estimate")
    build()

    supported = _rows(
        db_path,
        "SELECT * FROM claim WHERE entity_name = 'Alpha' AND subject = 'cost' AND support > 0",
    )
    assert supported == []

    if "project" in _tables(db_path):
        projects = _rows(db_path, "SELECT * FROM project WHERE name = 'Alpha'")
        for row in projects:
            assert row["cost"] is None

    corrections = _rows(db_path, "SELECT * FROM correction")
    assert any(
        r["verb"] == "not_a_fact" and r["status"] == "applied" for r in corrections
    ), corrections