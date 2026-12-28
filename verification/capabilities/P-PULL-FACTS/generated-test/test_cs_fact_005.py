# hotdocs-criterion: sha256:334bac3b2b4f29a2ec78951002d5af625fd66543b8c01ed4fe16d237d9391dce
"""CS-FACT-005: a misread correction, its withdrawal and a not-a-fact correction, end to end.

Given the workspace, script and real dmt of CS-FACT-004, built once with "factpull build",
"factpull correct Alpha cost 2500 --misread" and a rebuild show the corrected value with the
stated one beside it; withdrawing it and marking the statement not a fact leaves no supported
claim and no cost for "Alpha".
"""

import importlib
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


COMPONENT_MODULES = (
    "claim_identity",
    "discrepancy_task",
    "ledger_pipeline",
    "correction_ledger",
    "conversation_pipeline",
    "fact_ledger",
)


def find_gen():
    candidates = []
    for name in COMPONENT_MODULES:
        try:
            mod = importlib.import_module(name)
        except Exception:
            continue
        f = getattr(mod, "__file__", None)
        if not f:
            continue
        for p in Path(f).resolve().parents:
            if p.name == "gen":
                candidates.append(p)
                break
    for p in Path(__file__).resolve().parents:
        candidates.append(p / "gen")
    candidates.append(Path.cwd() / "gen")
    for c in candidates:
        if (c / "build-task").is_dir() and (c / "discrepancy-task").is_dir():
            return c
    for c in candidates:
        if c.is_dir():
            return c
    return None


def load_dep(gen, slug):
    module_name = slug.replace("-", "_")
    base = gen / slug
    flat = base / (module_name + ".py")
    path = flat if flat.is_file() else base / module_name / "__init__.py"
    if not path.is_file():
        pytest.fail("cannot find " + slug + " under " + str(gen))
    return load_module(str(path), module_name)


REPLY = (
    '{"type": "result", "is_error": false, "structured_output": {"facts": [{"kind": "attribute", "entity_type": '
    '"project", "entity_name": "Alpha", "attribute": "cost", "value": "2000", "value_type": "integer", "quote": '
    '"Project Alpha costs 2000", "confidence": 0.9}], "groups": [], "links": []}}'
)

MBOX = (
    "From a@x.org Mon Mar  4 10:00:00 2024\n"
    "From: Ada <a@x.org>\n"
    "To: team@x.org\n"
    "Subject: Projects\n"
    "Message-ID: <m1@x.org>\n"
    "Date: Mon, 4 Mar 2024 10:00:00 +0000\n"
    "\n"
    "Project Alpha costs 2000. Mina owns the Lighthouse project.\n"
    "\n"
)


def write_config(ws, fp_config):
    text = fp_config.default_config_text()
    text, n_provider = re.subn(
        r'(?m)^[ \t]*#?[ \t]*(provider[ \t]*=[ \t]*).*$', lambda m: m.group(1) + '"anthropic"', text, count=1
    )
    text, n_passes = re.subn(
        r'(?m)^[ \t]*#?[ \t]*(passes[ \t]*=[ \t]*).*$', lambda m: m.group(1) + "1", text, count=1
    )
    if n_provider == 0 and n_passes == 0:
        text = text.rstrip("\n") + '\n\n[model]\nprovider = "anthropic"\npasses = 1\n'
    elif n_provider == 0 or n_passes == 0:
        pytest.fail("cannot set the model provider and passes in the default config:\n" + text)
    (ws / "factpull.toml").write_text(text, encoding="utf-8")


def write_script(path):
    src = (
        "#!" + sys.executable + "\n"
        "import sys\n"
        "sys.stdin.read()\n"
        "sys.stdout.write(" + repr(REPLY) + ")\n"
        "sys.exit(0)\n"
    )
    path.write_text(src, encoding="utf-8")
    path.chmod(path.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)


def rows(db_path, table):
    import duckdb

    con = duckdb.connect(str(db_path), read_only=True)
    try:
        found = con.execute(
            "SELECT count(*) FROM information_schema.tables WHERE table_schema = 'main' AND table_name = ?",
            [table],
        ).fetchone()[0]
        if not found:
            return []
        cur = con.execute('SELECT * FROM main."' + table + '"')
        cols = [d[0] for d in cur.description]
        return [dict(zip(cols, r)) for r in cur.fetchall()]
    finally:
        con.close()


def text(v):
    return None if v is None else str(v)


def test_cs_fact_005(tmp_path, monkeypatch, capsys):
    import claim_identity  # noqa: F401
    import discrepancy_task

    gen = find_gen()
    if gen is None:
        pytest.fail("cannot find the gen directory of this repository")
    repo_root = str(gen.parent)

    dmt = os.path.join(os.path.dirname(sys.executable), "dmt")
    if not os.path.isfile(dmt):
        pytest.fail("the real dmt command is missing: " + dmt)
    monkeypatch.setenv("FACTPULL_DMT", dmt)

    ws = tmp_path / "ws"
    (ws / "sources").mkdir(parents=True)
    (ws / "sources" / "box.mbox").write_text(MBOX, encoding="utf-8")
    script = tmp_path / "claude-stub"
    write_script(script)
    monkeypatch.setenv("FACTPULL_CLAUDE", str(script))
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)

    fp_config = load_dep(gen, "fp-config")
    write_config(ws, fp_config)
    build_task = load_dep(gen, "build-task")
    monkeypatch.chdir(ws)

    def build():
        rc = build_task.main(["build", "--workspace", str(ws)], repo_root=repo_root)
        out = capsys.readouterr()
        assert (0 if rc is None else rc) == 0, "build failed:\n" + out.out + "\n" + out.err
        return out

    def correct(*args):
        rc = discrepancy_task.main(["correct", *args, "--workspace", str(ws)], repo_root=repo_root)
        out = capsys.readouterr()
        assert (0 if rc is None else rc) == 0, "correct failed:\n" + out.out + "\n" + out.err
        return out

    build()
    config = fp_config.load_config(str(ws))
    db_path = Path(field(field(config, "output"), "duckdb_path"))
    if not db_path.is_absolute():
        db_path = ws / db_path
    assert db_path.is_file()

    # Misread correction, then build.
    correct("Alpha", "cost", "2500", "--misread", "--note", "it says 2500")
    build()

    project = [r for r in rows(db_path, "project") if r.get("name") == "Alpha"]
    assert len(project) == 1, project
    assert text(project[0]["cost"]) == "2500"

    claims = [r for r in rows(db_path, "claim") if r["entity_name"] == "Alpha" and r["subject"] == "cost"]
    assert len(claims) == 1, claims
    assert text(claims[0]["current_value"]) == "2500"
    key = claims[0]["claim_key"]

    observations = [r for r in rows(db_path, "observation") if r["claim_key"] == key]
    assert observations
    for o in observations:
        assert text(o["value"]) == "2500"
        assert text(o["stated_value"]) == "2000"

    corrections = rows(db_path, "correction")
    assert len(corrections) == 1, corrections
    assert corrections[0]["verb"] == "misread"
    assert corrections[0]["status"] == "applied"
    misread_id = corrections[0]["correction_id"]

    # Withdraw it, mark the statement not a fact, then build.
    correct("--withdraw", misread_id, "--note", "undo")
    correct("Alpha", "cost", "--not-a-fact", "--note", "an estimate")
    build()

    claims = [r for r in rows(db_path, "claim") if r["entity_name"] == "Alpha" and r["subject"] == "cost"]
    for c in claims:
        assert not (c["support"] is not None and int(c["support"]) > 0), c

    for r in rows(db_path, "project"):
        if r.get("name") == "Alpha":
            assert r.get("cost") is None, r

    corrections = rows(db_path, "correction")
    assert any(r["verb"] == "not_a_fact" and r["status"] == "applied" for r in corrections), corrections