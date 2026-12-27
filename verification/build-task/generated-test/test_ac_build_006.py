# hotdocs-criterion: sha256:b7e29f4d0b70ced7273fb407d0bb77ea650788184ab4aadb1b72399a74cc737c
import hashlib
import importlib.util
import json
import os
import stat
import sys
import tempfile
import types
from pathlib import Path

import duckdb

import build_task


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def _gen_dir():
    return next(p for p in Path(build_task.__file__).resolve().parents if p.name == "gen")


def _load_dependency(slug):
    gen = _gen_dir()
    module_name = slug.replace("-", "_")
    base = gen / slug
    flat = base / (module_name + ".py")
    path = flat if flat.is_file() else base / module_name / "__init__.py"
    existing = sys.modules.get(module_name)
    if existing is not None and getattr(existing, "__file__", None):
        try:
            if Path(existing.__file__).resolve() == path.resolve():
                return existing
        except OSError:
            pass
    return load_module(str(path), module_name)


def _duckdb_type(logical):
    t = logical.strip().lower()
    if t.startswith("string"):
        return "VARCHAR"
    if t == "bigint":
        return "BIGINT"
    if t == "integer":
        return "INTEGER"
    if t == "smallint":
        return "SMALLINT"
    if t.startswith("decimal"):
        return t.upper()
    if t == "timestamp_tz":
        return "TIMESTAMPTZ"
    if t == "timestamp":
        return "TIMESTAMP"
    if t == "boolean":
        return "BOOLEAN"
    if t == "date":
        return "DATE"
    if t == "float64":
        return "DOUBLE"
    if t == "float32":
        return "REAL"
    return "VARCHAR"


def _q(name):
    return '"' + name.replace('"', '""') + '"'


def _write_fake_dmt(tmp_path, log_path, template_path):
    script = tmp_path / "fake_dmt"
    src = (
        "#!" + sys.executable + "\n"
        "import os\n"
        "import shutil\n"
        "import sys\n"
        "LOG = " + repr(str(log_path)) + "\n"
        "TEMPLATE = " + repr(str(template_path)) + "\n"
        "arg = sys.argv[1] if len(sys.argv) > 1 else ''\n"
        "with open(LOG, 'a') as fh:\n"
        "    fh.write(arg + '\\n')\n"
        "if arg == 'apply' and os.path.exists(TEMPLATE):\n"
        "    with open('profiles.yml', encoding='utf-8') as fh:\n"
        "        text = fh.read()\n"
        "    for line in text.splitlines():\n"
        "        s = line.strip()\n"
        "        if s.startswith('path:'):\n"
        "            p = s[5:].strip()\n"
        "            if len(p) >= 2 and p[0] == p[-1] and p[0] in ('\"', \"'\"):\n"
        "                p = p[1:-1]\n"
        "            shutil.copyfile(TEMPLATE, p)\n"
        "            break\n"
        "if arg == 'test':\n"
        "    print('Tests: 1 passed, 0 failed, 0 errored')\n"
        "sys.exit(0)\n"
    )
    script.write_text(src, encoding="utf-8")
    script.chmod(script.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return script


def test_ac_build_006(tmp_path, monkeypatch):
    gen = _gen_dir()
    repo_root = str(gen.parent)

    w = tmp_path / "w"
    sources = w / "sources"
    (sources / "sub1").mkdir(parents=True)
    (sources / "sub2").mkdir(parents=True)
    (sources / "t.csv").write_bytes(b"id\n1\n")
    (sources / "sub1" / "t.csv").write_bytes(b"id\n2\n")
    (sources / "sub2" / "t.csv").write_bytes(b"id\n3\n")
    vtt_bytes = "WEBVTT\n\n00:00:01.000 --> 00:00:02.000\n<v Ada>We ship Friday.\n".encode("utf-8")
    vtt_path = sources / "standup.vtt"
    vtt_path.write_bytes(vtt_bytes)

    duckdb_path = tmp_path / "factpull.duckdb"
    toml = (
        "[sources]\n"
        "paths = [\"sources\"]\n"
        "\n"
        "[model]\n"
        "provider = \"none\"\n"
        "\n"
        "[output]\n"
        "duckdb_path = " + json.dumps(str(duckdb_path)) + "\n"
    )
    (w / "factpull.toml").write_text(toml, encoding="utf-8")

    # Conversation model, from the real conversation-pipeline.
    conversation_pipeline = _load_dependency("conversation-pipeline")
    source = types.SimpleNamespace(
        source_id="sources/standup.vtt",
        kind="text",
        path=str(vtt_path),
        content_hash=hashlib.sha256(vtt_bytes).hexdigest(),
        media_type="text/vtt",
        meta={},
    )
    ledger_tmp = tempfile.mkdtemp(dir=str(tmp_path))
    conv = conversation_pipeline.build_conversations(
        [source], model=None, ledger_dir=ledger_tmp, repo_root=repo_root
    )
    conv_model = field(conv, "model")
    entity_types = list(field(conv_model, "entity_types"))
    e_count = len(entity_types)

    # Template DuckDB file.
    template_path = tmp_path / "template.duckdb"
    con = duckdb.connect(str(template_path))
    try:
        for name in ("t", "t_2", "t_3"):
            con.execute("CREATE TABLE main." + _q(name) + " (id BIGINT)")
        for et in entity_types:
            cols = []
            for f in field(et, "fields"):
                cols.append(_q(field(f, "name")) + " " + _duckdb_type(field(f, "type")))
            con.execute("CREATE TABLE main." + _q(field(et, "name")) + " (" + ", ".join(cols) + ")")
    finally:
        con.close()

    log_path = tmp_path / "dmt.log"
    dmt = _write_fake_dmt(tmp_path, log_path, template_path)
    monkeypatch.setenv("FACTPULL_DMT", str(dmt))

    import io
    import contextlib

    out = io.StringIO()
    err = io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = build_task.main(["build", "--workspace", str(w)], repo_root=repo_root)

    stdout = out.getvalue()
    assert code == 0, "stdout:\n" + stdout + "\nstderr:\n" + err.getvalue()
    lines = stdout.splitlines()
    assert len(lines) >= 4, stdout
    assert lines[0].startswith("Read 3 table(s) from 3 source(s)"), stdout
    assert lines[1].startswith("Read 1 conversation(s) with 1 message(s)"), stdout
    assert lines[2].startswith("Discrepancies: 0 open, 0 accepted, 0 resolved"), stdout
    assert lines[3].startswith("Model: " + str(3 + e_count) + " entities, "), stdout

    con = duckdb.connect(str(duckdb_path), read_only=True)
    try:
        for name in ("t", "t_2", "t_3"):
            n = con.execute("SELECT count(*) FROM main." + _q(name)).fetchone()[0]
            assert n == 1, name
        rows = con.execute('SELECT "text" FROM main."message"').fetchall()
    finally:
        con.close()
    assert rows == [("We ship Friday.",)]