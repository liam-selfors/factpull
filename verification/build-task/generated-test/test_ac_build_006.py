# hotdocs-criterion: sha256:9b48e0e51d77d251e329920ee727e572f8f5e2ee7c33c5247e898312e893d25e
import datetime
import hashlib
import importlib.util
import json
import os
import re
import stat
import sys
import types
from pathlib import Path

import duckdb

import build_task


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _gen_dir():
    return next(p for p in Path(build_task.__file__).resolve().parents if p.name == "gen")


def _load_dependency(slug):
    module_name = slug.replace("-", "_")
    base = _gen_dir() / slug
    flat = base / (module_name + ".py")
    path = flat if flat.is_file() else base / module_name / "__init__.py"
    existing = sys.modules.get(module_name)
    if existing is not None and getattr(existing, "__file__", None):
        if Path(existing.__file__).resolve() == path.resolve():
            return existing
    return load_module(str(path), module_name)


def _duck_type(logical):
    t = logical.strip().lower()
    if t.startswith("string"):
        return "VARCHAR"
    if t == "bigint":
        return "BIGINT"
    m = re.fullmatch(r"decimal\((\d+)\s*,\s*(\d+)\)", t)
    if m:
        return "DECIMAL(" + m.group(1) + "," + m.group(2) + ")"
    if t == "timestamp_tz":
        return "TIMESTAMPTZ"
    if t == "timestamp":
        return "TIMESTAMP"
    if t == "integer":
        return "INTEGER"
    if t == "smallint":
        return "SMALLINT"
    if t == "boolean":
        return "BOOLEAN"
    if t == "date":
        return "DATE"
    if t in ("float64", "float32"):
        return "DOUBLE"
    return "VARCHAR"


def _quote(name):
    return '"' + name.replace('"', '""') + '"'


def _write_fake_dmt(tmp_path):
    log = tmp_path / "dmt.log"
    template = tmp_path / "template.duckdb"
    script = tmp_path / "fake_dmt"
    src = (
        "#!" + sys.executable + "\n"
        "import os\n"
        "import shutil\n"
        "import sys\n"
        "LOG = " + repr(str(log)) + "\n"
        "TEMPLATE = " + repr(str(template)) + "\n"
        "arg = sys.argv[1] if len(sys.argv) > 1 else ''\n"
        "with open(LOG, 'a', encoding='utf-8') as f:\n"
        "    f.write(arg + '\\n')\n"
        "if arg == 'apply' and os.path.exists(TEMPLATE):\n"
        "    target = None\n"
        "    with open('profiles.yml', encoding='utf-8') as f:\n"
        "        for line in f:\n"
        "            s = line.strip()\n"
        "            if s.startswith('path:'):\n"
        "                v = s[len('path:'):].strip()\n"
        "                if len(v) >= 2 and v[0] == v[-1] and v[0] in ('\"', \"'\"):\n"
        "                    v = v[1:-1]\n"
        "                target = v\n"
        "    if target:\n"
        "        shutil.copyfile(TEMPLATE, target)\n"
        "if arg == 'test':\n"
        "    print('Tests: 1 passed, 0 failed, 0 errored')\n"
        "sys.exit(0)\n"
    )
    script.write_text(src, encoding="utf-8")
    script.chmod(script.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return script, log


def test_ac_build_006(tmp_path, monkeypatch, capsys):
    workspace = tmp_path / "ws"
    sources = workspace / "sources"
    (sources / "sub1").mkdir(parents=True)
    (sources / "sub2").mkdir(parents=True)
    (sources / "t.csv").write_bytes(b"id\n1\n")
    (sources / "sub1" / "t.csv").write_bytes(b"id\n2\n")
    (sources / "sub2" / "t.csv").write_bytes(b"id\n3\n")
    vtt_bytes = "WEBVTT\n\n00:00:01.000 --> 00:00:02.000\n<v Ada>We ship Friday.\n".encode("utf-8")
    (sources / "standup.vtt").write_bytes(vtt_bytes)

    duckdb_path = tmp_path / "out.duckdb"
    config = (
        "[model]\n"
        "provider = \"none\"\n"
        "\n"
        "[output]\n"
        "duckdb_path = " + json.dumps(str(duckdb_path)) + "\n"
    )
    (workspace / "factpull.toml").write_text(config, encoding="utf-8")

    # The conversation model, from conversation-pipeline itself.
    conversation_pipeline = _load_dependency("conversation-pipeline")
    vtt_source = types.SimpleNamespace(
        source_id="sources/standup.vtt",
        kind="text",
        path=str(sources / "standup.vtt"),
        content_hash=hashlib.sha256(vtt_bytes).hexdigest(),
        media_type="text/vtt",
        meta={},
    )
    ledger_dir = tmp_path / "conv_ledger"
    ledger_dir.mkdir()
    now = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    conv = conversation_pipeline.build_conversations(
        [vtt_source],
        model=None,
        cache_dir=str(tmp_path / "conv_cache"),
        reserved=["t", "t_2", "t_3"],
        ledger_dir=str(ledger_dir),
        now=now,
        tables=[
            {"source_id": "sources/sub1/t.csv", "entity": "t", "columns": ["id"], "rows": [["2"]]},
            {"source_id": "sources/sub2/t.csv", "entity": "t_2", "columns": ["id"], "rows": [["3"]]},
            {"source_id": "sources/t.csv", "entity": "t_3", "columns": ["id"], "rows": [["1"]]},
        ],
        repo_root=str(_gen_dir().parent),
    )
    conv_model = field(conv, "model")

    template = tmp_path / "template.duckdb"
    con = duckdb.connect(str(template))
    try:
        for name in ("t", "t_2", "t_3"):
            con.execute("CREATE TABLE main." + _quote(name) + " (id BIGINT)")
        for entity in field(conv_model, "entity_types"):
            cols = []
            for f in field(entity, "fields"):
                cols.append(_quote(field(f, "name")) + " " + _duck_type(field(f, "type")))
            con.execute(
                "CREATE TABLE main." + _quote(field(entity, "name")) + " (" + ", ".join(cols) + ")"
            )
    finally:
        con.close()

    dmt, log = _write_fake_dmt(tmp_path)
    monkeypatch.setenv("FACTPULL_DMT", str(dmt))
    capsys.readouterr()

    code = build_task.main(["build", "--workspace", str(workspace)])
    out = capsys.readouterr()

    assert code == 0, out.err
    lines = out.out.splitlines()
    assert len(lines) >= 4, out.out
    assert lines[0].startswith("Read 3 table(s) from 3 source(s)"), out.out
    assert lines[1].startswith("Read 1 conversation(s) with 1 message(s)"), out.out
    assert lines[2].startswith("Discrepancies: 0 open, 0 accepted, 0 resolved"), out.out
    assert lines[3].startswith("Model: 20 entities, "), out.out

    assert duckdb_path.exists()
    con = duckdb.connect(str(duckdb_path), read_only=True)
    try:
        for name in ("t", "t_2", "t_3"):
            count = con.execute("SELECT count(*) FROM main." + _quote(name)).fetchone()[0]
            assert count == 1, name
        rows = con.execute('SELECT "text" FROM main."message"').fetchall()
    finally:
        con.close()
    assert len(rows) == 1
    assert rows[0][0] == "We ship Friday."