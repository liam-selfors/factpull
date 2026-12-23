# hotdocs-criterion: sha256:278d1400b1f255e79b914908e18e121229a6df7e638aa2a4b03b1163ea649389
import hashlib
import importlib.util
import json
import os
import stat
import sys
from pathlib import Path
from types import SimpleNamespace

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


def _tool_gen():
    return next(p for p in Path(build_task.__file__).resolve().parents if p.name == "gen")


def _dep_path(gen, slug):
    module_name = slug.replace("-", "_")
    base = gen / slug
    flat = base / (module_name + ".py")
    if flat.is_file():
        return flat, module_name
    return base / module_name / "__init__.py", module_name


def _duck_type(logical):
    t = str(logical).strip()
    low = t.lower()
    if low.startswith("string"):
        return "VARCHAR"
    if low == "bigint":
        return "BIGINT"
    if low.startswith("decimal"):
        return "DECIMAL" + t[len("decimal"):]
    if low == "timestamp_tz":
        return "TIMESTAMPTZ"
    if low == "timestamp":
        return "TIMESTAMP"
    if low == "integer":
        return "INTEGER"
    if low == "smallint":
        return "SMALLINT"
    if low == "boolean":
        return "BOOLEAN"
    if low == "date":
        return "DATE"
    if low == "float64":
        return "DOUBLE"
    if low == "float32":
        return "FLOAT"
    return "VARCHAR"


def _qi(name):
    return '"' + str(name).replace('"', '""') + '"'


def _write_fake_dmt(tmp_path, template, log_path):
    script = tmp_path / "fake_dmt.py"
    src = (
        "#!" + sys.executable + "\n"
        "import os\n"
        "import shutil\n"
        "import sys\n"
        "LOG = " + repr(str(log_path)) + "\n"
        "TEMPLATE = " + repr(str(template)) + "\n"
        "args = sys.argv[1:]\n"
        "cmd = args[0] if args else ''\n"
        "with open(LOG, 'a', encoding='utf-8') as f:\n"
        "    f.write(cmd + '\\n')\n"
        "if cmd == 'apply' and os.path.exists(TEMPLATE):\n"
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
        "if cmd == 'test':\n"
        "    print('Tests: 1 passed, 0 failed, 0 errored')\n"
        "sys.exit(0)\n"
    )
    script.write_text(src, encoding="utf-8")
    script.chmod(script.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return script


def test_ac_build_006(tmp_path, monkeypatch, capsys):
    gen = _tool_gen()
    tool_root = gen.parent
    monkeypatch.chdir(tool_root)

    w = tmp_path / "ws"
    sources = w / "sources"
    (sources / "sub1").mkdir(parents=True)
    (sources / "sub2").mkdir(parents=True)
    (sources / "t.csv").write_text("id\n1\n", encoding="utf-8")
    (sources / "sub1" / "t.csv").write_text("id\n2\n", encoding="utf-8")
    (sources / "sub2" / "t.csv").write_text("id\n3\n", encoding="utf-8")
    vtt_text = "WEBVTT\n\n00:00:01.000 --> 00:00:02.000\n<v Ada>We ship Friday.\n"
    vtt = sources / "standup.vtt"
    vtt.write_text(vtt_text, encoding="utf-8")

    duckdb_path = tmp_path / "out.duckdb"
    toml = (
        "[model]\n"
        "provider = \"none\"\n"
        "\n"
        "[output]\n"
        "duckdb_path = " + json.dumps(str(duckdb_path)) + "\n"
    )
    (w / "factpull.toml").write_text(toml, encoding="utf-8")

    # The conversation model, from conversation-pipeline itself.
    cp_path, cp_name = _dep_path(gen, "conversation-pipeline")
    cp = load_module(str(cp_path), cp_name)
    probe_ledger = tmp_path / "probe_ledger"
    probe_ledger.mkdir()
    probe_cache = tmp_path / "probe_llm"
    probe_cache.mkdir()
    conv_source = SimpleNamespace(
        source_id="sources/standup.vtt",
        kind="text",
        path=str(vtt),
        content_hash=hashlib.sha256(vtt.read_bytes()).hexdigest(),
        media_type="text/vtt",
        meta={},
    )
    conv = cp.build_conversations(
        [conv_source],
        model=None,
        cache_dir=str(probe_cache),
        reserved=["t", "t_2", "t_3"],
        ledger_dir=str(probe_ledger),
        now="2026-01-01T00:00:00Z",
        repo_root=str(tool_root),
    )
    conv_model = field(conv, "model")

    template = tmp_path / "template.duckdb"
    con = duckdb.connect(str(template))
    try:
        for name in ("t", "t_2", "t_3"):
            con.execute("CREATE TABLE main." + _qi(name) + " (id BIGINT)")
        for et in field(conv_model, "entity_types"):
            cols = []
            for f in field(et, "fields"):
                cols.append(_qi(field(f, "name")) + " " + _duck_type(field(f, "type")))
            con.execute("CREATE TABLE main." + _qi(field(et, "name")) + " (" + ", ".join(cols) + ")")
    finally:
        con.close()

    log_path = tmp_path / "dmt.log"
    dmt = _write_fake_dmt(tmp_path, template, log_path)
    monkeypatch.setenv("FACTPULL_DMT", str(dmt))

    code = build_task.main(["build", "--workspace", str(w)], repo_root=str(tool_root))
    captured = capsys.readouterr()

    assert code == 0, captured.out + "\n" + captured.err
    lines = captured.out.splitlines()
    assert len(lines) >= 4, captured.out
    assert lines[0].startswith("Read 3 table(s) from 3 source(s)"), captured.out
    assert lines[1].startswith("Read 1 conversation(s) with 1 message(s)"), captured.out
    assert lines[2].startswith("Discrepancies: 0 open, 0 accepted, 0 resolved"), captured.out
    assert lines[3].startswith("Model: 20 entities, "), captured.out

    con = duckdb.connect(str(duckdb_path), read_only=True)
    try:
        for name in ("t", "t_2", "t_3"):
            n = con.execute("SELECT count(*) FROM main." + _qi(name)).fetchone()[0]
            assert n == 1, name
        rows = con.execute('SELECT "text" FROM main.message').fetchall()
        assert rows == [("We ship Friday.",)]
    finally:
        con.close()