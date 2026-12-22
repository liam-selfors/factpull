# hotdocs-criterion: sha256:338bb7ba07a92f9377c23028574f58946b29fbbd8ba5da29b4b12d447a511939
import hashlib
import importlib.util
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
    t = logical.strip()
    low = t.lower()
    if low == "string" or low.startswith("string("):
        return "VARCHAR"
    if low == "bigint":
        return "BIGINT"
    if low.startswith("decimal("):
        m = re.match(r"decimal\((\d+)\s*,\s*(\d+)\)", low)
        return "DECIMAL(" + m.group(1) + "," + m.group(2) + ")"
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
        return "REAL"
    if low == "json":
        return "VARCHAR"
    return "VARCHAR"


def _quote(name):
    return '"' + name.replace('"', '""') + '"'


def _write_fake_dmt(tmp_path, log_path, template_path):
    script = tmp_path / "fake_dmt.py"
    lines = [
        "#!" + sys.executable,
        "import os",
        "import shutil",
        "import sys",
        "LOG = " + repr(str(log_path)),
        "TEMPLATE = " + repr(str(template_path)),
        "arg = sys.argv[1] if len(sys.argv) > 1 else ''",
        "with open(LOG, 'a', encoding='utf-8') as fh:",
        "    fh.write(arg + '\\n')",
        "if arg == 'apply' and os.path.exists(TEMPLATE):",
        "    target = None",
        "    with open('profiles.yml', encoding='utf-8') as fh:",
        "        for line in fh:",
        "            s = line.strip()",
        "            if s.startswith('path:'):",
        "                target = s[len('path:'):].strip()",
        "                if len(target) >= 2 and target[0] == target[-1] and target[0] in ('\"', \"'\"):",
        "                    target = target[1:-1]",
        "    if target:",
        "        shutil.copyfile(TEMPLATE, target)",
        "if arg == 'test':",
        "    print('Tests: 1 passed, 0 failed, 0 errored')",
        "sys.exit(0)",
    ]
    script.write_text("\n".join(lines) + "\n", encoding="utf-8")
    script.chmod(script.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return script


def test_ac_build_006_tables_and_conversation_build(tmp_path, monkeypatch, capsys):
    workspace = tmp_path / "w"
    sources = workspace / "sources"
    (sources / "sub1").mkdir(parents=True)
    (sources / "sub2").mkdir(parents=True)
    (sources / "t.csv").write_bytes(b"id\n1\n")
    (sources / "sub1" / "t.csv").write_bytes(b"id\n2\n")
    (sources / "sub2" / "t.csv").write_bytes(b"id\n3\n")
    vtt_bytes = b"WEBVTT\n\n00:00:01.000 --> 00:00:02.000\n<v Ada>We ship Friday.\n"
    (sources / "standup.vtt").write_bytes(vtt_bytes)

    duckdb_path = tmp_path / "out.duckdb"
    toml = (
        "[model]\n"
        "provider = \"none\"\n"
        "\n"
        "[output]\n"
        "duckdb_path = " + '"' + str(duckdb_path).replace("\\", "\\\\").replace('"', '\\"') + '"' + "\n"
    )
    (workspace / "factpull.toml").write_text(toml, encoding="utf-8")

    # Build the conversation model the way the build would, to create its tables.
    conversation_pipeline = _load_dependency("conversation-pipeline")
    source = types.SimpleNamespace(
        source_id="sources/standup.vtt",
        kind="text",
        path=str(sources / "standup.vtt"),
        content_hash=hashlib.sha256(vtt_bytes).hexdigest(),
        media_type="text/vtt",
        meta={},
    )
    ledger_tmp = tmp_path / "ledger_for_model"
    ledger_tmp.mkdir()
    conv = conversation_pipeline.build_conversations(
        [source],
        model=None,
        ledger_dir=str(ledger_tmp),
        now="2026-01-01T00:00:00Z",
        repo_root=str(_gen_dir().parent),
    )
    conv_model = field(conv, "model")

    template_path = tmp_path / "template.duckdb"
    con = duckdb.connect(str(template_path))
    try:
        for name in ("t", "t_2", "t_3"):
            con.execute("CREATE TABLE main." + _quote(name) + " (" + _quote("id") + " BIGINT)")
        created = {"t", "t_2", "t_3"}
        for entity in field(conv_model, "entity_types"):
            ename = field(entity, "name")
            if ename in created:
                continue
            cols = []
            for f in field(entity, "fields"):
                cols.append(_quote(field(f, "name")) + " " + _duckdb_type(field(f, "type")))
            con.execute("CREATE TABLE main." + _quote(ename) + " (" + ", ".join(cols) + ")")
            created.add(ename)
    finally:
        con.close()

    log_path = tmp_path / "dmt.log"
    fake = _write_fake_dmt(tmp_path, log_path, template_path)
    monkeypatch.setenv("FACTPULL_DMT", str(fake))

    rc = build_task.main(["build", "--workspace", str(workspace)])
    out = capsys.readouterr().out
    lines = out.splitlines()

    assert rc == 0, out
    assert len(lines) >= 4, out
    assert lines[0].startswith("Read 3 table(s) from 3 source(s)"), out
    assert lines[1].startswith("Read 1 conversation(s) with 1 message(s)"), out
    assert lines[2].startswith("Discrepancies: 0 open, 0 accepted, 0 resolved"), out
    assert lines[3].startswith("Model: 20 entities, "), out

    assert log_path.is_file()
    assert "apply" in log_path.read_text(encoding="utf-8").split()

    con = duckdb.connect(str(duckdb_path), read_only=True)
    try:
        for name in ("t", "t_2", "t_3"):
            count = con.execute("SELECT COUNT(*) FROM main." + _quote(name)).fetchone()[0]
            assert count == 1, name
        rows = con.execute("SELECT " + _quote("text") + " FROM main." + _quote("message")).fetchall()
    finally:
        con.close()
    assert len(rows) == 1
    assert rows[0][0] == "We ship Friday."