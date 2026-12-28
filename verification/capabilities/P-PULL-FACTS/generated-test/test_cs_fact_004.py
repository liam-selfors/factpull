# hotdocs-criterion: sha256:7a8cf94bcd690828b549a82c785bae53341395b230257d7b0f2199e72ba5f1f1
"""CS-FACT-004: a missing fact a person adds with "factpull correct --missing"
is applied by the next build, and withdrawing it removes it again."""

import importlib.util
import json
import os
import stat
import sys
from pathlib import Path

import pytest

import claim_identity
import discrepancy_task  # noqa: F401  (the component is importable; the gen copy is used below)


REPLY = (
    '{"type": "result", "is_error": false, "structured_output": {"facts": [{"kind": "attribute", "entity_type": '
    '"project", "entity_name": "Alpha", "attribute": "cost", "value": "2000", "value_type": "integer", "quote": '
    '"Project Alpha costs 2000", "confidence": 0.9}], "groups": [], "links": []}}'
)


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
    assert path.is_file(), "no module file for " + slug
    return load_module(str(path), module_name)


def run_main(main, argv, repo_root):
    try:
        rc = main(argv, repo_root=repo_root)
    except SystemExit as e:
        rc = e.code
    return 0 if rc is None else rc


def rows(db_path, table):
    import duckdb

    con = duckdb.connect(str(db_path), read_only=True)
    try:
        cur = con.execute("SELECT * FROM main." + table)
        cols = [d[0] for d in cur.description]
        return [dict(zip(cols, r)) for r in cur.fetchall()]
    finally:
        con.close()


def write_workspace(ws):
    ws.mkdir(parents=True, exist_ok=True)
    (ws / "factpull.toml").write_text(
        "[model]\n" + "provider = " + json.dumps("anthropic") + "\n\n" + "[extract]\n" + "passes = 1\n",
        encoding="utf-8",
    )
    src = ws / "sources"
    src.mkdir()
    mbox = (
        "From a@x.org Mon Mar  4 10:00:00 2024\n"
        "From: Ada <a@x.org>\n"
        "To: Team <team@x.org>\n"
        "Subject: Projects\n"
        "Message-ID: <m1@x.org>\n"
        "Date: Mon, 4 Mar 2024 10:00:00 +0000\n"
        "Content-Type: text/plain; charset=utf-8\n"
        "\n"
        "Project Alpha costs 2000. Mina owns the Lighthouse project.\n"
        "\n"
    )
    (src / "box.mbox").write_text(mbox, encoding="utf-8")


def write_claude_script(directory):
    directory.mkdir(parents=True, exist_ok=True)
    script = directory / "fake_claude"
    source = (
        "#!" + sys.executable + "\n"
        "import sys\n"
        "sys.stdin.read()\n"
        "sys.stdout.write(" + repr(REPLY) + " + '\\n')\n"
        "sys.stdout.flush()\n"
        "sys.exit(0)\n"
    )
    script.write_text(source, encoding="utf-8")
    script.chmod(script.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return script


def db_path_for(ws, fp_config):
    config = fp_config.load_config(str(ws))
    path = field(field(config, "output"), "duckdb_path")
    path = str(path)
    if not os.path.isabs(path):
        path = os.path.join(str(ws), path)
    return path


def test_cs_fact_004_missing_fact_applied_then_withdrawn(tmp_path, monkeypatch, capsys):
    dmt = os.path.join(os.path.dirname(sys.executable), "dmt")
    if not os.path.isfile(dmt):
        pytest.fail("the real dmt command is missing at " + dmt)

    ws = tmp_path / "ws"
    write_workspace(ws)
    script = write_claude_script(tmp_path / "bin")

    monkeypatch.setenv("FACTPULL_CLAUDE", str(script))
    monkeypatch.setenv("FACTPULL_DMT", dmt)
    monkeypatch.chdir(ws)

    repo_root = str(gen_dir().parent)
    build_task = load_gen("build-task")
    disc_task = load_gen("discrepancy-task")
    fp_config = load_gen("fp-config")

    def build():
        capsys.readouterr()
        rc = run_main(build_task.main, ["build", "--workspace", str(ws)], repo_root)
        out = capsys.readouterr()
        return rc, out.out + "\n" + out.err

    def correct(args):
        capsys.readouterr()
        rc = run_main(disc_task.main, ["correct"] + args + ["--workspace", str(ws)], repo_root)
        out = capsys.readouterr()
        return rc, out.out + "\n" + out.err

    # First build.
    rc, out = build()
    assert rc == 0, out

    # Add the missing fact.
    rc, out = correct(
        [
            "--missing", "Lighthouse", "owner", "Mina",
            "--type", "project",
            "--source", "sources/box.mbox",
            "--message", "<m1@x.org>",
            "--quote", "Mina owns the Lighthouse project.",
            "--note", "seen",
        ]
    )
    assert rc == 0, out

    # Second build.
    rc, out = build()
    assert rc == 0, out
    lines = [line.strip() for line in out.splitlines()]
    assert "Corrections: 1 applied, 0 not applied, 0 disputed" in lines, out

    db = db_path_for(ws, fp_config)
    assert os.path.isfile(db), db

    corrections = rows(db, "correction")
    assert len(corrections) == 1, corrections
    corr = corrections[0]
    assert corr["verb"] == "missing"
    assert corr["status"] == "applied"
    cid = corr["correction_id"]
    assert cid

    obs = [r for r in rows(db, "observation") if r.get("entity_name") == "Lighthouse"]
    assert len(obs) == 1, obs
    o = obs[0]
    assert o["entity_type"] == "project"
    assert o["attribute"] == "owner"
    assert o["value"] == "Mina"
    assert o["source_id"] == "sources/box.mbox"
    assert o["message_id"] == "<m1@x.org>"
    assert o["quote"] == "Mina owns the Lighthouse project."
    entered_by = o["entered_by"]
    assert isinstance(entered_by, str) and entered_by.startswith("person:") and len(entered_by) > len("person:")
    assert o["correction_id"] == cid

    runs = rows(db, "extraction_run")
    run = [r for r in runs if r["run_id"] == o["run_id"]]
    assert len(run) == 1, runs
    assert run[0]["kind"] == "correction"
    assert run[0]["model_name"] == "correction"

    claims = [
        r for r in rows(db, "claim")
        if r.get("entity_name") == "Lighthouse" and r.get("subject") == "owner"
    ]
    assert claims, rows(db, "claim")
    assert any(c["current_value"] == "mina" for c in claims), claims

    # Withdraw it and build again.
    rc, out = correct(["--withdraw", str(cid), "--note", "undo"])
    assert rc == 0, out
    rc, out = build()
    assert rc == 0, out

    def names_lighthouse(r):
        for key in ("entity_name", "target_name"):
            v = r.get(key)
            if isinstance(v, str) and v.casefold() == "lighthouse":
                return True
        return False

    assert not [r for r in rows(db, "observation") if names_lighthouse(r)]
    assert not [r for r in rows(db, "claim") if names_lighthouse(r)]
    assert not [r for r in rows(db, "extraction_run") if r.get("kind") == "correction"]

    corrections = [r for r in rows(db, "correction") if r["correction_id"] == cid]
    assert len(corrections) == 1, rows(db, "correction")
    assert corrections[0]["status"] == "withdrawn"