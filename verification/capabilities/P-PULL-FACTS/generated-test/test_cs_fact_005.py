# hotdocs-criterion: sha256:4d0ccc7f1df72584e56554a712cee858fcb12c029b26c76e85eb659a60bcd7f9
import importlib.util
import os
import re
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


def find_gen():
    import claim_identity
    import discrepancy_task

    for mod in (discrepancy_task, claim_identity):
        here = Path(mod.__file__).resolve()
        for p in here.parents:
            if p.name == "gen" and (p / "build-task").is_dir():
                return p
            if (p / "gen" / "build-task").is_dir():
                return p / "gen"
        for p in here.parents:
            if p.name == "gen":
                return p
    cwd = Path.cwd().resolve()
    for p in [cwd] + list(cwd.parents):
        if (p / "gen" / "build-task").is_dir():
            return p / "gen"
    pytest.fail("cannot find the gen directory holding build-task")


def load_dep(gen, slug):
    module_name = slug.replace("-", "_")
    base = gen / slug
    path = base / (module_name + ".py")
    if not path.is_file():
        path = base / module_name / "__init__.py"
    if not path.is_file():
        pytest.fail("cannot find dependency " + slug + " under " + str(gen))
    return load_module(str(path), module_name)


REPLY = (
    '{"type": "result", "is_error": false, "structured_output": {"facts": [{"kind": "attribute", '
    '"entity_type": "project", "entity_name": "Alpha", "attribute": "cost", "value": "2000", '
    '"value_type": "integer", "quote": "Project Alpha costs 2000", "confidence": 0.9}], '
    '"groups": [], "links": []}}'
)

MBOX = (
    "From a@x.org Mon Mar  4 10:00:00 2024\n"
    "From: Ada <a@x.org>\n"
    "To: Team <team@x.org>\n"
    "Subject: Projects\n"
    "Date: Mon, 04 Mar 2024 10:00:00 +0000\n"
    "Message-ID: <m1@x.org>\n"
    "\n"
    "Project Alpha costs 2000. Mina owns the Lighthouse project.\n"
    "\n"
)


def set_key(text, key, value_literal, after_key=None):
    pattern = re.compile(r"^(\s*)" + re.escape(key) + r"\s*=.*$", re.MULTILINE)
    if pattern.search(text):
        return pattern.sub(lambda m: m.group(1) + key + " = " + value_literal, text, count=1)
    if after_key is not None:
        ap = re.compile(r"^(\s*)" + re.escape(after_key) + r"\s*=.*$", re.MULTILINE)
        m = ap.search(text)
        if m:
            return text[: m.end()] + "\n" + m.group(1) + key + " = " + value_literal + text[m.end():]
    return None


def make_workspace(tmp_path, gen):
    ws = tmp_path / "ws"
    (ws / "sources").mkdir(parents=True)
    (ws / "sources" / "box.mbox").write_text(MBOX, encoding="utf-8")
    fp_config = load_dep(gen, "fp-config")
    text = fp_config.default_config_text()
    t2 = set_key(text, "provider", '"anthropic"')
    assert t2 is not None, "default config has no provider key:\n" + text
    t3 = set_key(t2, "passes", "1", after_key="provider")
    assert t3 is not None, "cannot set passes in config:\n" + t2
    (ws / "factpull.toml").write_text(t3, encoding="utf-8")
    cfg = fp_config.load_config(str(ws))
    db_path = str(field(field(cfg, "output"), "duckdb_path"))
    if not os.path.isabs(db_path):
        db_path = os.path.join(str(ws), db_path)
    return ws, db_path


def write_claude(tmp_path):
    script = tmp_path / "fake_claude.py"
    src = (
        "#!" + sys.executable + "\n"
        "import sys\n"
        "sys.stdin.read()\n"
        "sys.stdout.write(" + repr(REPLY) + ")\n"
        "sys.stdout.write('\\n')\n"
        "sys.exit(0)\n"
    )
    script.write_text(src, encoding="utf-8")
    script.chmod(script.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return str(script)


def rows(db_path, sql, params=()):
    import duckdb

    con = duckdb.connect(db_path, read_only=True)
    try:
        cur = con.execute(sql, list(params))
        cols = [d[0] for d in cur.description]
        return [dict(zip(cols, r)) for r in cur.fetchall()]
    finally:
        con.close()


def table_exists(db_path, name):
    r = rows(
        db_path,
        "SELECT table_name FROM information_schema.tables WHERE table_schema = 'main' AND table_name = ?",
        [name],
    )
    return bool(r)


def test_cs_fact_005(tmp_path, monkeypatch):
    import discrepancy_task

    dmt = os.path.join(os.path.dirname(sys.executable), "dmt")
    if not os.path.exists(dmt):
        pytest.fail("real dmt command not found at " + dmt)
    monkeypatch.setenv("FACTPULL_DMT", dmt)
    monkeypatch.setenv("FACTPULL_CLAUDE", write_claude(tmp_path))
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)

    gen = find_gen()
    repo_root = str(gen.parent)

    ws, db_path = make_workspace(tmp_path, gen)
    monkeypatch.chdir(str(ws))
    build_task = load_dep(gen, "build-task")

    def build():
        rc = build_task.main(["build", "--workspace", str(ws)], repo_root=repo_root)
        assert rc in (0, None), "build exited " + repr(rc)

    def correct(args):
        rc = discrepancy_task.main(["correct"] + args + ["--workspace", str(ws)], repo_root=repo_root)
        assert rc == 0, "correct " + repr(args) + " exited " + repr(rc)

    build()

    # First step: misread correction
    correct(["Alpha", "cost", "2500", "--misread", "--note", "it says 2500"])
    build()

    proj = rows(db_path, "SELECT * FROM main.project WHERE name = 'Alpha'")
    assert len(proj) == 1, repr(proj)
    assert proj[0]["cost"] is not None and str(proj[0]["cost"]).strip() == "2500", repr(proj[0])

    claims = rows(
        db_path,
        "SELECT * FROM main.claim WHERE entity_name = 'Alpha' AND subject = 'cost'",
    )
    assert len(claims) >= 1
    claim = claims[0]
    assert claim["current_value"] == "2500", repr(claim)

    obs = rows(
        db_path,
        "SELECT * FROM main.observation WHERE claim_key = ?",
        [claim["claim_key"]],
    )
    assert obs, "no observation for the Alpha cost claim"
    for o in obs:
        assert o["value"] == "2500", repr(o)
        assert o["stated_value"] == "2000", repr(o)

    corr = rows(db_path, "SELECT * FROM main.correction")
    assert len(corr) == 1, repr(corr)
    assert corr[0]["verb"] == "misread"
    assert corr[0]["status"] == "applied"
    cid = corr[0]["correction_id"]

    # Second step: withdraw, then not a fact
    correct(["--withdraw", cid, "--note", "undo"])
    correct(["Alpha", "cost", "--not-a-fact", "--note", "an estimate"])
    build()

    claims2 = rows(
        db_path,
        "SELECT * FROM main.claim WHERE entity_name = 'Alpha' AND subject = 'cost'",
    )
    for c in claims2:
        assert c["support"] is None or int(c["support"]) <= 0, "claim still supported: " + repr(c)

    if table_exists(db_path, "project"):
        proj2 = rows(db_path, "SELECT * FROM main.project WHERE name = 'Alpha'")
        for p in proj2:
            assert p.get("cost") is None, "project Alpha still has a cost: " + repr(p)

    corr2 = rows(db_path, "SELECT * FROM main.correction")
    assert any(r["verb"] == "not_a_fact" and r["status"] == "applied" for r in corr2), repr(corr2)