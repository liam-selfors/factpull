# hotdocs-criterion: sha256:dd267e3c09c358829dbb140020e69af5186ffccd0f40bb7826c40b2c739374da
import importlib.util
import os
import re
import stat
import sys
from pathlib import Path

import pytest

import claim_identity


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def find_gen():
    candidates = []
    try:
        here = Path(claim_identity.__file__).resolve()
        candidates.extend(here.parents)
    except Exception:
        pass
    for p in candidates:
        if p.name == "gen":
            return p
    starts = [Path.cwd()] + [Path(e) for e in sys.path if e]
    try:
        starts.append(Path(__file__).resolve().parent)
    except Exception:
        pass
    for start in starts:
        try:
            start = start.resolve()
        except Exception:
            continue
        for p in [start] + list(start.parents):
            g = p / "gen"
            if (g / "build-task").is_dir() and (g / "discrepancy-task").is_dir():
                return g
            if p.name == "gen" and (p / "build-task").is_dir():
                return p
    return None


def load_dep(gen, slug):
    module_name = slug.replace("-", "_")
    base = gen / slug
    flat = base / (module_name + ".py")
    path = flat if flat.is_file() else base / module_name / "__init__.py"
    return load_module(str(path), module_name)


REPLY = (
    '{"type": "result", "is_error": false, "structured_output": {"facts": [{"kind": "attribute", "entity_type": '
    '"project", "entity_name": "Alpha", "attribute": "cost", "value": "2000", "value_type": "integer", "quote": '
    '"Project Alpha costs 2000", "confidence": 0.9}], "groups": [], "links": []}}'
)

MBOX = (
    "From a@x.org Mon Mar  4 10:00:00 2024\n"
    "From: Ada <a@x.org>\n"
    "Subject: Projects\n"
    "Message-ID: <m1@x.org>\n"
    "Date: Mon, 04 Mar 2024 10:00:00 +0000\n"
    "\n"
    "Project Alpha costs 2000. Mina owns the Lighthouse project.\n"
    "\n"
)


def write_config(ws, fp_config):
    text = fp_config.default_config_text()
    prov = r"(?m)^[ \t]*#?[ \t]*provider[ \t]*=.*$"
    pas = r"(?m)^[ \t]*#?[ \t]*passes[ \t]*=.*$"
    if re.search(prov, text):
        text = re.sub(prov, 'provider = "anthropic"', text, count=1)
        if re.search(pas, text):
            text = re.sub(pas, "passes = 1", text, count=1)
        else:
            text = re.sub(r'(?m)^provider = "anthropic"$', 'provider = "anthropic"\npasses = 1', text, count=1)
    else:
        if not text.endswith("\n"):
            text += "\n"
        text += '\n[model]\nprovider = "anthropic"\npasses = 1\n'
    (ws / "factpull.toml").write_text(text, encoding="utf-8")


def rows(con, sql, params=()):
    cur = con.execute(sql, list(params))
    cols = [d[0] for d in cur.description]
    return [dict(zip(cols, r)) for r in cur.fetchall()]


def test_cs_fact_004(tmp_path, monkeypatch, capsys):
    import duckdb

    gen = find_gen()
    assert gen is not None, "cannot find the gen directory of this repository"
    repo_root = str(gen.parent)

    dmt = os.path.join(os.path.dirname(sys.executable), "dmt")
    if not os.path.exists(dmt):
        pytest.fail("the real dmt command is missing: " + dmt)

    fp_config = load_dep(gen, "fp-config")
    build_task = load_dep(gen, "build-task")
    discrepancy_task = load_dep(gen, "discrepancy-task")

    ws = tmp_path / "ws"
    (ws / "sources").mkdir(parents=True)
    write_config(ws, fp_config)
    (ws / "sources" / "box.mbox").write_bytes(MBOX.encode("utf-8"))

    script = tmp_path / "bin" / "fake_claude"
    script.parent.mkdir()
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
    monkeypatch.chdir(ws)

    def build():
        capsys.readouterr()
        rc = build_task.main(["build", "--workspace", str(ws)], repo_root=repo_root)
        out = capsys.readouterr()
        return rc, out.out + "\n" + out.err

    def correct(args):
        capsys.readouterr()
        rc = discrepancy_task.main(["correct"] + args + ["--workspace", str(ws)], repo_root=repo_root)
        out = capsys.readouterr()
        return rc, out.out + "\n" + out.err

    def db_path():
        p = str(fp_config.load_config(str(ws)).output.duckdb_path)
        return p if os.path.isabs(p) else os.path.join(str(ws), p)

    rc, out = build()
    assert (rc or 0) == 0, out

    rc, out = correct([
        "--missing", "Lighthouse", "owner", "Mina",
        "--type", "project",
        "--source", "sources/box.mbox",
        "--message", "<m1@x.org>",
        "--quote", "Mina owns the Lighthouse project.",
        "--note", "seen",
    ])
    assert (rc or 0) == 0, out

    rc, out = build()
    assert (rc or 0) == 0, out
    lines = [ln.strip() for ln in out.splitlines()]
    assert "Corrections: 1 applied, 0 not applied, 0 disputed" in lines, out

    con = duckdb.connect(db_path(), read_only=True)
    try:
        obs = rows(con, "select * from observation where entity_name = 'Lighthouse'")
        assert len(obs) == 1, obs
        o = obs[0]
        assert o["entity_type"] == "project"
        assert o["entity_name"] == "Lighthouse"
        assert o["attribute"] == "owner"
        assert o["value"] == "Mina"
        assert o["source_id"] == "sources/box.mbox"
        assert o["message_id"] == "<m1@x.org>"
        assert o["quote"] == "Mina owns the Lighthouse project."
        assert isinstance(o["entered_by"], str)
        assert o["entered_by"].startswith("person:") and len(o["entered_by"]) > len("person:")

        corr = rows(con, "select * from correction")
        assert len(corr) == 1, corr
        assert corr[0]["verb"] == "missing"
        assert corr[0]["status"] == "applied"
        correction_id = corr[0]["correction_id"]
        assert o["correction_id"] == correction_id

        runs = rows(con, "select * from extraction_run where run_id = ?", [o["run_id"]])
        assert len(runs) == 1, runs
        assert runs[0]["kind"] == "correction"
        assert runs[0]["model_name"] == "correction"

        claims = rows(
            con,
            "select * from claim where entity_name = 'Lighthouse' and subject = 'owner'",
        )
        assert any(c["current_value"] == "mina" for c in claims), claims
    finally:
        con.close()

    rc, out = correct(["--withdraw", correction_id, "--note", "undo"])
    assert (rc or 0) == 0, out

    rc, out = build()
    assert (rc or 0) == 0, out

    con = duckdb.connect(db_path(), read_only=True)
    try:
        assert rows(con, "select * from observation where lower(entity_name) = 'lighthouse'") == []
        assert rows(con, "select * from claim where lower(entity_name) = 'lighthouse'") == []
        assert rows(con, "select * from extraction_run where kind = 'correction'") == []
        corr = rows(con, "select * from correction where correction_id = ?", [correction_id])
        assert len(corr) == 1, corr
        assert corr[0]["status"] == "withdrawn"
    finally:
        con.close()