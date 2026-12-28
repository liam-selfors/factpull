# hotdocs-criterion: sha256:7671286f9fb0a0ef0ed44b88e7451396b885613561a0412c5d675d23379a674d
import importlib.util
import os
import stat
import sys
from pathlib import Path

import pytest

import claim_identity
import discrepancy_task


REPLY = (
    '{"type": "result", "is_error": false, "structured_output": {"facts": [{"kind": "attribute", '
    '"entity_type": "project", "entity_name": "Alpha", "attribute": "cost", "value": "2000", '
    '"value_type": "integer", "quote": "Project Alpha costs 2000", "confidence": 0.9}], '
    '"groups": [], "links": []}}'
)

MBOX = (
    "From a@x.org Mon Mar  4 10:00:00 2024\n"
    "From: Ada <a@x.org>\n"
    "Message-ID: <m1@x.org>\n"
    "Date: Mon, 4 Mar 2024 10:00:00 +0000\n"
    "Content-Type: text/plain; charset=utf-8\n"
    "\n"
    "Project Alpha costs 2000. Mina owns the Lighthouse project.\n"
    "\n"
)


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _gen_dir():
    return next(p for p in Path(claim_identity.__file__).resolve().parents if p.name == "gen")


def _load_dep(gen, slug):
    module_name = slug.replace("-", "_")
    base = gen / slug
    flat = base / (module_name + ".py")
    path = flat if flat.is_file() else base / module_name / "__init__.py"
    assert path.is_file(), "missing component " + slug
    return load_module(str(path), module_name)


def _config_text(default_text):
    lines = default_text.splitlines()
    out = []
    provider_at = None
    has_passes = False
    for line in lines:
        stripped = line.strip()
        key = stripped.split("=", 1)[0].strip() if "=" in stripped and not stripped.startswith("#") else None
        indent = line[: len(line) - len(line.lstrip())]
        if key == "provider":
            out.append(indent + 'provider = "anthropic"')
            provider_at = len(out) - 1
        elif key == "passes":
            out.append(indent + "passes = 1")
            has_passes = True
        else:
            out.append(line)
    if provider_at is None:
        if "[model]" in [l.strip() for l in out]:
            idx = [l.strip() for l in out].index("[model]")
            out.insert(idx + 1, 'provider = "anthropic"')
            provider_at = idx + 1
        else:
            out.append("")
            out.append("[model]")
            out.append('provider = "anthropic"')
            provider_at = len(out) - 1
    if not has_passes:
        indent = out[provider_at][: len(out[provider_at]) - len(out[provider_at].lstrip())]
        out.insert(provider_at + 1, indent + "passes = 1")
    return "\n".join(out) + "\n"


def _code(fn):
    try:
        rc = fn()
    except SystemExit as e:
        rc = e.code
    return 0 if rc is None else rc


def _rows(con, sql, params=()):
    cur = con.execute(sql, list(params))
    cols = [d[0] for d in cur.description]
    return [dict(zip(cols, r)) for r in cur.fetchall()]


def test_cs_fact_004_missing_fact_correction_and_withdraw(tmp_path, monkeypatch, capsys):
    import duckdb

    gen = _gen_dir()
    repo_root = str(gen.parent)

    dmt = os.path.join(os.path.dirname(sys.executable), "dmt")
    assert os.path.isfile(dmt), "real dmt command not found at " + dmt

    fp_config = _load_dep(gen, "fp-config")
    build_task = _load_dep(gen, "build-task")

    ws = tmp_path / "ws"
    (ws / "sources").mkdir(parents=True)
    (ws / "factpull.toml").write_text(_config_text(fp_config.default_config_text()), encoding="utf-8")
    (ws / "sources" / "box.mbox").write_text(MBOX, encoding="utf-8")

    bindir = tmp_path / "bin"
    bindir.mkdir()
    script = bindir / "fake_claude"
    script.write_text(
        "#!" + sys.executable + "\n"
        "import sys\n"
        "sys.stdin.read()\n"
        "sys.stdout.write(" + repr(REPLY) + ")\n",
        encoding="utf-8",
    )
    script.chmod(script.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)

    monkeypatch.setenv("FACTPULL_CLAUDE", str(script))
    monkeypatch.setenv("FACTPULL_DMT", dmt)
    monkeypatch.chdir(ws)
    wsp = str(ws)

    def build():
        rc = _code(lambda: build_task.main(["build", "--workspace", wsp], repo_root=repo_root))
        out = capsys.readouterr()
        return rc, out.out + "\n" + out.err

    def correct(args):
        rc = _code(lambda: discrepancy_task.main(["correct"] + args + ["--workspace", wsp], repo_root=repo_root))
        out = capsys.readouterr()
        return rc, out.out + "\n" + out.err

    rc, out = build()
    assert rc == 0, out

    rc, out = correct([
        "--missing", "Lighthouse", "owner", "Mina",
        "--type", "project",
        "--source", "sources/box.mbox",
        "--message", "<m1@x.org>",
        "--quote", "Mina owns the Lighthouse project.",
        "--note", "seen",
    ])
    assert rc == 0, out

    rc, out = build()
    assert rc == 0, out
    assert "Corrections: 1 applied, 0 not applied, 0 disputed" in [l.strip() for l in out.splitlines()], out

    db_path = str(field(field(fp_config.load_config(wsp), "output"), "duckdb_path"))
    if not os.path.isabs(db_path):
        db_path = os.path.join(wsp, db_path)
    assert os.path.isfile(db_path)

    con = duckdb.connect(db_path, read_only=True)
    try:
        obs = _rows(con, "SELECT * FROM main.observation WHERE entity_name = 'Lighthouse'")
        assert len(obs) == 1, obs
        o = obs[0]
        assert o["entity_type"] == "project"
        assert o["attribute"] == "owner"
        assert o["value"] == "Mina"
        assert o["source_id"] == "sources/box.mbox"
        assert o["message_id"] == "<m1@x.org>"
        assert o["quote"] == "Mina owns the Lighthouse project."
        assert o["entered_by"] is not None and o["entered_by"].startswith("person:")
        assert len(o["entered_by"]) > len("person:")
        cid = o["correction_id"]
        assert cid

        runs = _rows(con, "SELECT * FROM main.extraction_run WHERE run_id = ?", [o["run_id"]])
        assert len(runs) == 1, runs
        assert runs[0]["kind"] == "correction"
        assert runs[0]["model_name"] == "correction"

        claims = _rows(
            con,
            "SELECT * FROM main.claim WHERE entity_name = 'Lighthouse' AND subject = 'owner'",
        )
        assert claims, "no Lighthouse owner claim"
        assert any(c["current_value"] == "mina" for c in claims), claims

        corr = _rows(con, "SELECT * FROM main.correction")
        assert len(corr) == 1, corr
        assert corr[0]["verb"] == "missing"
        assert corr[0]["status"] == "applied"
        assert corr[0]["correction_id"] == cid
    finally:
        con.close()

    rc, out = correct(["--withdraw", cid, "--note", "undo"])
    assert rc == 0, out

    rc, out = build()
    assert rc == 0, out

    con = duckdb.connect(db_path, read_only=True)
    try:
        obs = _rows(con, "SELECT * FROM main.observation")
        for r in obs:
            assert "lighthouse" not in str(r.get("entity_name") or "").lower(), r
            assert "lighthouse" not in str(r.get("target_name") or "").lower(), r
        claims = _rows(con, "SELECT * FROM main.claim")
        for r in claims:
            assert "lighthouse" not in str(r.get("entity_name") or "").lower(), r
            assert "lighthouse" not in str(r.get("target_name") or "").lower(), r
        runs = _rows(con, "SELECT * FROM main.extraction_run WHERE kind = 'correction'")
        assert runs == [], runs
        corr = _rows(con, "SELECT * FROM main.correction WHERE correction_id = ?", [cid])
        assert len(corr) == 1, corr
        assert corr[0]["status"] == "withdrawn"
    finally:
        con.close()