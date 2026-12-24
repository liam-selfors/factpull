# hotdocs-criterion: sha256:dadffcde4fe55acdc6bf6fc44b088045167edc98f6376681a83343260c969b72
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


def _dependency_path(slug):
    module_name = slug.replace("-", "_")
    local = Path(".").resolve() / "gen" / slug
    if local.is_dir():
        base = local
    else:
        gen = next(p for p in Path(build_task.__file__).resolve().parents if p.name == "gen")
        base = gen / slug
    flat = base / (module_name + ".py")
    if flat.is_file():
        return flat, module_name
    return base / module_name / "__init__.py", module_name


def _duckdb_type(logical):
    t = logical.strip().lower()
    if t.startswith("string"):
        return "VARCHAR"
    if t == "bigint":
        return "BIGINT"
    m = re.match(r"^decimal\s*\((\d+)\s*,\s*(\d+)\)$", t)
    if m:
        return "DECIMAL(" + m.group(1) + "," + m.group(2) + ")"
    if t == "decimal":
        return "DECIMAL(18,3)"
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
    if t == "float32":
        return "REAL"
    if t == "float64":
        return "DOUBLE"
    return "VARCHAR"


def _quote(name):
    return '"' + name.replace('"', '""') + '"'


def _write_fake_dmt(tmp_path, log_path, template_path):
    script = tmp_path / "fake_dmt"
    lines = [
        "#!" + sys.executable,
        "import os",
        "import shutil",
        "import sys",
        "LOG = " + repr(str(log_path)),
        "TEMPLATE = " + repr(str(template_path)),
        "arg = sys.argv[1] if len(sys.argv) > 1 else ''",
        "with open(LOG, 'a', encoding='utf-8') as f:",
        "    f.write(arg + '\\n')",
        "if arg == 'apply' and os.path.exists(TEMPLATE):",
        "    target = None",
        "    with open('profiles.yml', encoding='utf-8') as f:",
        "        for line in f:",
        "            s = line.strip()",
        "            if s.startswith('path:'):",
        "                target = s[len('path:'):].strip().strip(chr(39) + chr(34))",
        "    if target:",
        "        shutil.copyfile(TEMPLATE, target)",
        "if arg == 'test':",
        "    print('Tests: 1 passed, 0 failed, 0 errored')",
        "sys.exit(0)",
    ]
    script.write_text("\n".join(lines) + "\n", encoding="utf-8")
    script.chmod(script.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return script


def test_ac_build_006(tmp_path, monkeypatch, capsys):
    ws = tmp_path / "ws"
    sources = ws / "sources"
    (sources / "sub1").mkdir(parents=True)
    (sources / "sub2").mkdir(parents=True)
    (sources / "t.csv").write_bytes(b"id\n1\n")
    (sources / "sub1" / "t.csv").write_bytes(b"id\n2\n")
    (sources / "sub2" / "t.csv").write_bytes(b"id\n3\n")
    vtt_bytes = b"WEBVTT\n\n00:00:01.000 --> 00:00:02.000\n<v Ada>We ship Friday.\n"
    (sources / "standup.vtt").write_bytes(vtt_bytes)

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
    (ws / "factpull.toml").write_text(toml, encoding="utf-8")

    # The conversation model, from conversation-pipeline itself.
    cp_path, cp_name = _dependency_path("conversation-pipeline")
    cp = load_module(str(cp_path), cp_name)
    vtt_source = types.SimpleNamespace(
        source_id="sources/standup.vtt",
        kind="text",
        path=str((sources / "standup.vtt").resolve()),
        content_hash=hashlib.sha256(vtt_bytes).hexdigest(),
        media_type="text/vtt",
        meta={},
    )
    probe_ledger = tmp_path / "probe_ledger"
    probe_ledger.mkdir()
    conv = cp.build_conversations(
        [vtt_source],
        model=None,
        reserved=["t", "t_2", "t_3"],
        ledger_dir=str(probe_ledger),
        now="2026-01-01T00:00:00Z",
    )
    conv_model = field(conv, "model")
    conv_entities = list(field(conv_model, "entity_types"))

    template = tmp_path / "template.duckdb"
    con = duckdb.connect(str(template))
    try:
        for name in ("t", "t_2", "t_3"):
            con.execute("CREATE TABLE main." + _quote(name) + " (id BIGINT)")
        for et in conv_entities:
            cols = []
            for f in field(et, "fields"):
                cols.append(_quote(field(f, "name")) + " " + _duckdb_type(field(f, "type")))
            con.execute(
                "CREATE TABLE main." + _quote(field(et, "name")) + " (" + ", ".join(cols) + ")"
            )
    finally:
        con.close()

    log_path = tmp_path / "dmt.log"
    dmt = _write_fake_dmt(tmp_path, log_path, template)
    monkeypatch.setenv("FACTPULL_DMT", str(dmt))

    rc = build_task.main(["build", "--workspace", str(ws)])
    captured = capsys.readouterr()

    assert rc == 0, captured.out + "\n" + captured.err
    lines = captured.out.splitlines()
    assert len(lines) >= 4, captured.out
    assert lines[0].startswith("Read 3 table(s) from 3 source(s)"), lines
    assert lines[1].startswith("Read 1 conversation(s) with 1 message(s)"), lines
    assert lines[2].startswith("Discrepancies: 0 open, 0 accepted, 0 resolved"), lines
    assert lines[3].startswith("Model: 21 entities, "), lines

    con = duckdb.connect(str(duckdb_path), read_only=True)
    try:
        for name in ("t", "t_2", "t_3"):
            count = con.execute("SELECT count(*) FROM main." + _quote(name)).fetchone()[0]
            assert count == 1, name
        rows = con.execute('SELECT "text" FROM main."message"').fetchall()
        assert len(rows) == 1
        assert rows[0][0] == "We ship Friday."
    finally:
        con.close()