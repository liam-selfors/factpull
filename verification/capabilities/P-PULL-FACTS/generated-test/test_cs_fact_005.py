# hotdocs-criterion: sha256:bdcb3f950d09871282441aa305b050df69919a08f9880faabcb5cc802202955d
"""CS-FACT-005: a misread correction, then a not-a-fact correction, of an extracted attribute.

Runs this repository's build-task and discrepancy-task in process against a workspace
whose model is a stand-in script, with the real dmt command.
"""

import importlib.util
import json
import os
import re
import stat
import sys
from pathlib import Path

import pytest

import claim_identity
import discrepancy_task


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def gen_dir():
    return next(p for p in Path(claim_identity.__file__).resolve().parents if p.name == "gen")


def load_gen(slug):
    module_name = slug.replace("-", "_")
    base = gen_dir() / slug
    flat = base / (module_name + ".py")
    path = flat if flat.is_file() else base / module_name / "__init__.py"
    return load_module(str(path), module_name)


def section_of(lines, index):
    for j in range(index, -1, -1):
        m = re.match(r"^\s*\[+\s*([^\]]+?)\s*\]+\s*$", lines[j])
        if m:
            return m.group(1).strip()
    return ""


def find_key(lines, key):
    hits = [i for i, line in enumerate(lines) if re.match(r"^\s*" + key + r"\s*=", line)]
    for i in hits:
        if "model" in section_of(lines, i).lower():
            return i
    return hits[0] if hits else None


def config_text(fp_config):
    lines = fp_config.default_config_text().splitlines()
    i = find_key(lines, "provider")
    if i is None:
        header = next((k for k, line in enumerate(lines) if line.strip() == "[model]"), None)
        if header is None:
            lines += ["", "[model]", 'provider = "anthropic"', "passes = 1"]
            return "\n".join(lines) + "\n"
        lines.insert(header + 1, 'provider = "anthropic"')
        i = header + 1
    else:
        lines[i] = 'provider = "anthropic"'
    j = find_key(lines, "passes")
    if j is None:
        lines.insert(i + 1, "passes = 1")
    else:
        lines[j] = "passes = 1"
    return "\n".join(lines) + "\n"


MBOX = (
    "From a@x.org Mon Mar  4 10:00:00 2024\n"
    "From: Ada <a@x.org>\n"
    "To: Team <team@x.org>\n"
    "Subject: Status\n"
    "Message-ID: <m1@x.org>\n"
    "Date: Mon, 04 Mar 2024 10:00:00 +0000\n"
    "Content-Type: text/plain; charset=utf-8\n"
    "\n"
    "Project Alpha costs 2000. Mina owns the Lighthouse project.\n"
    "\n"
)

REPLY = (
    '{"type": "result", "is_error": false, "structured_output": {"facts": [{"kind": "attribute", "entity_type": '
    '"project", "entity_name": "Alpha", "attribute": "cost", "value": "2000", "value_type": "integer", "quote": '
    '"Project Alpha costs 2000", "confidence": 0.9}], "groups": [], "links": []}}'
)


def run(fn):
    try:
        rc = fn()
    except SystemExit as exc:
        rc = exc.code
    return 0 if rc is None else int(rc)


def rows(db_path, sql, params=()):
    import duckdb

    con = duckdb.connect(db_path, read_only=True)
    try:
        cur = con.execute(sql, list(params))
        names = [d[0] for d in cur.description]
        return [dict(zip(names, r)) for r in cur.fetchall()]
    finally:
        con.close()


def text(v):
    return None if v is None else str(v)


def test_cs_fact_005_misread_then_not_a_fact(tmp_path, monkeypatch):
    dmt = os.path.join(os.path.dirname(sys.executable), "dmt")
    if not os.path.isfile(dmt):
        pytest.fail("real dmt command not found at " + dmt)

    repo_root = str(gen_dir().parent)
    fp_config = load_gen("fp-config")
    build_task = load_gen("build-task")

    ws = tmp_path / "ws"
    (ws / "sources").mkdir(parents=True)
    (ws / "factpull.toml").write_text(config_text(fp_config), encoding="utf-8")
    (ws / "sources" / "box.mbox").write_text(MBOX, encoding="utf-8")

    script = tmp_path / "claude_stub.py"
    script.write_text(
        "#!" + sys.executable + "\n"
        "import sys\n"
        "sys.stdin.read()\n"
        "sys.stdout.write(" + repr(REPLY) + ")\n"
        "sys.exit(0)\n",
        encoding="utf-8",
    )
    script.chmod(script.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)

    monkeypatch.setenv("FACTPULL_CLAUDE", str(script))
    monkeypatch.setenv("FACTPULL_DMT", dmt)
    monkeypatch.chdir(tmp_path)

    cfg = fp_config.load_config(str(ws))
    db_path = str(field(field(cfg, "output"), "duckdb_path"))
    if not os.path.isabs(db_path):
        db_path = str(ws / db_path)

    def build():
        return run(lambda: build_task.main(["build", "--workspace", str(ws)], repo_root=repo_root))

    def correct(*args):
        return run(lambda: discrepancy_task.main(["correct", *args, "--workspace", str(ws)], repo_root=repo_root))

    assert build() == 0

    # First When: misread correction, then build.
    assert correct("Alpha", "cost", "2500", "--misread", "--note", "it says 2500") == 0
    assert build() == 0
    assert os.path.isfile(db_path)

    project = rows(db_path, 'SELECT * FROM main."project" WHERE name = ?', ["Alpha"])
    assert len(project) == 1
    assert text(project[0]["cost"]) == "2500"

    claims = rows(
        db_path,
        "SELECT * FROM main.claim WHERE entity_name = ? AND subject = ?",
        ["Alpha", "cost"],
    )
    assert len(claims) == 1
    assert text(claims[0]["current_value"]) == "2500"

    obs = rows(db_path, "SELECT * FROM main.observation WHERE claim_key = ?", [claims[0]["claim_key"]])
    assert obs, "no observation of the Alpha cost claim"
    for o in obs:
        assert text(o["value"]) == "2500"
        assert text(o["stated_value"]) == "2000"

    corrections = rows(db_path, "SELECT * FROM main.correction")
    assert len(corrections) == 1
    assert corrections[0]["verb"] == "misread"
    assert corrections[0]["status"] == "applied"
    cid = corrections[0]["correction_id"]

    # Second When: withdraw, not-a-fact, build.
    assert correct("--withdraw", cid, "--note", "undo") == 0
    assert correct("Alpha", "cost", "--not-a-fact", "--note", "an estimate") == 0
    assert build() == 0

    claims = rows(
        db_path,
        "SELECT * FROM main.claim WHERE entity_name = ? AND subject = ?",
        ["Alpha", "cost"],
    )
    for c in claims:
        assert c["support"] is None or int(c["support"]) <= 0, c

    project = rows(db_path, 'SELECT * FROM main."project" WHERE name = ?', ["Alpha"])
    for p in project:
        assert p["cost"] is None, p

    corrections = rows(db_path, "SELECT * FROM main.correction")
    assert any(r["verb"] == "not_a_fact" and r["status"] == "applied" for r in corrections), corrections