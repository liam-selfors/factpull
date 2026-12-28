# hotdocs-criterion: sha256:3a2ba26353e10f82d105597721fafd1af7653c103db368e95a4f80935a232789
import contextlib
import importlib.util
import io
import os
import re
import stat
import sys
from pathlib import Path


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

    for p in Path(claim_identity.__file__).resolve().parents:
        if p.name == "gen":
            return p
    for cand in (Path.cwd() / "gen", Path(os.environ.get("FACTPULL_REPO_ROOT", ".")) / "gen"):
        if cand.is_dir():
            return cand.resolve()
    raise AssertionError("cannot find the gen directory")


def gen_module(gen, slug):
    module_name = slug.replace("-", "_")
    base = gen / slug
    flat = base / (module_name + ".py")
    path = flat if flat.is_file() else base / module_name / "__init__.py"
    assert path.is_file(), "missing " + str(path)
    return load_module(str(path), module_name)


REPLY = (
    '{"type": "result", "is_error": false, "structured_output": {"facts": [{"kind": "attribute", "entity_type": '
    '"project", "entity_name": "Alpha", "attribute": "cost", "value": "2000", "value_type": "integer", "quote": '
    '"Project Alpha costs 2000", "confidence": 0.9}], "groups": [], "links": []}}'
)

MBOX = (
    "From a@x.org Mon Mar  4 10:00:00 2024\n"
    "From: Ada <a@x.org>\n"
    "To: Team <team@x.org>\n"
    "Subject: Projects\n"
    "Message-ID: <m1@x.org>\n"
    "Date: Mon, 04 Mar 2024 10:00:00 +0000\n"
    "Content-Type: text/plain; charset=utf-8\n"
    "\n"
    "Project Alpha costs 2000. Mina owns the Lighthouse project.\n"
    "\n"
)


def make_config(fp_config):
    text = fp_config.default_config_text()
    text, n = re.subn(r'(?m)^(\s*provider\s*=\s*).*$', lambda m: m.group(1) + '"anthropic"', text)
    assert n >= 1, "default config has no provider setting:\n" + text
    text, n = re.subn(r'(?m)^(\s*passes\s*=\s*).*$', lambda m: m.group(1) + "1", text)
    if n == 0:
        text = re.sub(r'(?m)^(\s*provider\s*=\s*"anthropic"\s*)$', lambda m: m.group(1) + "\npasses = 1",
                      text, count=1)
    return text


def run_main(main, argv, repo_root):
    out = io.StringIO()
    err = io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        rc = main(argv, repo_root=repo_root)
    return rc, out.getvalue(), err.getvalue()


def query(db, sql, params=()):
    import duckdb

    con = duckdb.connect(db, read_only=True)
    try:
        cur = con.execute(sql, list(params))
        cols = [d[0] for d in cur.description]
        return [dict(zip(cols, r)) for r in cur.fetchall()]
    finally:
        con.close()


def test_cs_fact_004_missing_fact_correction_applied_and_withdrawn(tmp_path, monkeypatch):
    dmt = os.path.join(os.path.dirname(sys.executable), "dmt")
    assert os.path.isfile(dmt), "real dmt command not found at " + dmt

    gen = find_gen()
    repo_root = str(gen.parent)

    fp_config = gen_module(gen, "fp-config")
    build_task = gen_module(gen, "build-task")
    discrepancy_task = gen_module(gen, "discrepancy-task")

    ws = tmp_path / "ws"
    (ws / "sources").mkdir(parents=True)
    (ws / "factpull.toml").write_text(make_config(fp_config), encoding="utf-8")
    (ws / "sources" / "box.mbox").write_text(MBOX, encoding="utf-8")

    script = tmp_path / "bin" / "fake_claude"
    script.parent.mkdir()
    script.write_text(
        "#!" + sys.executable + "\n"
        "import sys\n"
        "sys.stdin.read()\n"
        "sys.stdout.write(" + repr(REPLY) + " + " + repr("\n") + ")\n"
        "sys.exit(0)\n",
        encoding="utf-8",
    )
    script.chmod(script.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)

    monkeypatch.setenv("FACTPULL_CLAUDE", str(script))
    monkeypatch.setenv("FACTPULL_DMT", dmt)
    monkeypatch.chdir(tmp_path)

    wsarg = str(ws)

    rc, out, err = run_main(build_task.main, ["build", "--workspace", wsarg], repo_root)
    assert (rc or 0) == 0, "first build failed: " + out + err

    rc, out, err = run_main(discrepancy_task.main, [
        "correct", "--missing", "Lighthouse", "owner", "Mina", "--type", "project",
        "--source", "sources/box.mbox", "--message", "<m1@x.org>",
        "--quote", "Mina owns the Lighthouse project.", "--note", "seen", "--workspace", wsarg,
    ], repo_root)
    assert rc == 0, "correct failed: " + out + err

    rc, out, err = run_main(build_task.main, ["build", "--workspace", wsarg], repo_root)
    assert (rc or 0) == 0, "second build failed: " + out + err
    lines = [ln.strip() for ln in out.splitlines()]
    assert "Corrections: 1 applied, 0 not applied, 0 disputed" in lines, out

    db = str(field(field(fp_config.load_config(wsarg), "output"), "duckdb_path"))
    if not os.path.isabs(db):
        db = os.path.join(wsarg, db)
    assert os.path.isfile(db), db

    corrections = query(db, "SELECT * FROM main.correction")
    assert len(corrections) == 1, corrections
    corr = corrections[0]
    assert corr["verb"] == "missing"
    assert corr["status"] == "applied"
    cid = corr["correction_id"]

    obs = query(db, "SELECT * FROM main.observation WHERE entity_name = 'Lighthouse'")
    matching = [
        o for o in obs
        if o["entity_type"] == "project" and o["attribute"] == "owner" and o["value"] == "Mina"
        and o["source_id"] == "sources/box.mbox" and o["message_id"] == "<m1@x.org>"
        and o["quote"] == "Mina owns the Lighthouse project."
    ]
    assert len(matching) == 1, obs
    o = matching[0]
    assert isinstance(o["entered_by"], str) and o["entered_by"].startswith("person:")
    assert len(o["entered_by"]) > len("person:")
    assert o["correction_id"] == cid

    runs = query(db, "SELECT * FROM main.extraction_run WHERE run_id = ?", (o["run_id"],))
    assert len(runs) == 1, runs
    assert runs[0]["kind"] == "correction"
    assert runs[0]["model_name"] == "correction"

    claims = query(db, "SELECT * FROM main.claim WHERE entity_name = 'Lighthouse' AND subject = 'owner'")
    assert any(c["current_value"] == "mina" for c in claims), claims

    rc, out, err = run_main(discrepancy_task.main, [
        "correct", "--withdraw", cid, "--note", "undo", "--workspace", wsarg,
    ], repo_root)
    assert rc == 0, "withdraw failed: " + out + err

    rc, out, err = run_main(build_task.main, ["build", "--workspace", wsarg], repo_root)
    assert (rc or 0) == 0, "third build failed: " + out + err

    obs = query(db, "SELECT * FROM main.observation")
    for row in obs:
        assert str(row.get("entity_name") or "").casefold() != "lighthouse", row
        assert str(row.get("target_name") or "").casefold() != "lighthouse", row
    claims = query(db, "SELECT * FROM main.claim")
    for row in claims:
        assert str(row.get("entity_name") or "").casefold() != "lighthouse", row
        assert str(row.get("target_name") or "").casefold() != "lighthouse", row
    runs = query(db, "SELECT * FROM main.extraction_run WHERE kind = 'correction'")
    assert runs == [], runs
    corrections = query(db, "SELECT * FROM main.correction WHERE correction_id = ?", (cid,))
    assert len(corrections) == 1, corrections
    assert corrections[0]["status"] == "withdrawn"