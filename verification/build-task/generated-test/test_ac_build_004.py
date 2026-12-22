# hotdocs-criterion: sha256:abd3bb0b44a7f3e12c66f9ceb6bf767d34a86a321702e62e5ce4ee4cae483d01
import hashlib
import importlib.util
import os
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


VTT_TEXT = "WEBVTT\n\n00:00:01.000 --> 00:00:02.000\n<v Ada>We ship Friday.\n"


def tool_root():
    gen = next(p for p in Path(build_task.__file__).resolve().parents if p.name == "gen")
    return gen.parent


def load_conversation_pipeline():
    base = tool_root() / "gen" / "conversation-pipeline"
    flat = base / "conversation_pipeline.py"
    path = flat if flat.is_file() else base / "conversation_pipeline" / "__init__.py"
    return load_module(str(path), "conversation_pipeline")


def duckdb_type(logical):
    text = str(logical).strip().lower()
    base = text.split("(", 1)[0]
    if base == "string":
        return "VARCHAR"
    if base == "bigint":
        return "BIGINT"
    if base == "integer":
        return "INTEGER"
    if base == "smallint":
        return "SMALLINT"
    if base == "decimal":
        return text.upper()
    if base == "timestamp_tz":
        return "TIMESTAMPTZ"
    if base == "timestamp":
        return "TIMESTAMP"
    if base == "boolean":
        return "BOOLEAN"
    if base == "date":
        return "DATE"
    if base == "float64":
        return "DOUBLE"
    if base == "float32":
        return "REAL"
    return "VARCHAR"


def quote_ident(name):
    return '"' + str(name).replace('"', '""') + '"'


def write_fake_dmt(tmp_path, log_path, template_path):
    script = tmp_path / "fake_dmt.py"
    lines = [
        "#!" + sys.executable,
        "import os",
        "import shutil",
        "import sys",
        "LOG = " + repr(str(log_path)),
        "TEMPLATE = " + repr(str(template_path)),
        "cmd = sys.argv[1] if len(sys.argv) > 1 else ''",
        "with open(LOG, 'a', encoding='utf-8') as f:",
        "    f.write(cmd + '\\n')",
        "if cmd == 'apply' and os.path.exists(TEMPLATE):",
        "    target = None",
        "    with open('profiles.yml', encoding='utf-8') as f:",
        "        for line in f:",
        "            s = line.strip()",
        "            if s.startswith('path:'):",
        "                target = s[len('path:'):].strip().strip(\"'\").strip('\"')",
        "    if target:",
        "        shutil.copyfile(TEMPLATE, target)",
        "if cmd == 'test':",
        "    print('Tests: 1 passed, 0 failed, 0 errored')",
        "sys.exit(0)",
    ]
    script.write_text("\n".join(lines) + "\n", encoding="utf-8")
    script.chmod(script.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return script


def test_ac_build_004_conversation_only_build_loads_messages(tmp_path, monkeypatch, capsys):
    workspace = tmp_path / "ws"
    sources_dir = workspace / "sources"
    sources_dir.mkdir(parents=True)
    vtt_path = sources_dir / "standup.vtt"
    vtt_path.write_bytes(VTT_TEXT.encode("utf-8"))
    (workspace / "factpull.toml").write_text(
        '[model]\nprovider = "none"\n\n[output]\nduckdb_path = "factpull.duckdb"\n',
        encoding="utf-8",
    )
    duckdb_path = workspace / "factpull.duckdb"

    # Build the conversation model the same way the build will, to create its tables.
    conversation_pipeline = load_conversation_pipeline()
    source = types.SimpleNamespace(
        source_id="sources/standup.vtt",
        kind="text",
        path=str(vtt_path),
        content_hash=hashlib.sha256(vtt_path.read_bytes()).hexdigest(),
        media_type="text/vtt",
        meta={},
    )
    ledger_dir = tmp_path / "probe-ledger"
    ledger_dir.mkdir()
    cache_dir = tmp_path / "probe-cache"
    conv = conversation_pipeline.build_conversations(
        [source],
        model=None,
        cache_dir=str(cache_dir),
        reserved=[],
        ledger_dir=str(ledger_dir),
        now="2026-01-01T00:00:00Z",
        tables=[],
        repo_root=str(tool_root()),
    )
    conv_model = field(conv, "model")

    template_path = tmp_path / "template.duckdb"
    con = duckdb.connect(str(template_path))
    try:
        for entity in field(conv_model, "entity_types"):
            cols = []
            for fld in field(entity, "fields"):
                cols.append(quote_ident(field(fld, "name")) + " " + duckdb_type(field(fld, "type")))
            con.execute(
                "CREATE TABLE main." + quote_ident(field(entity, "name")) + " (" + ", ".join(cols) + ")"
            )
    finally:
        con.close()

    log_path = tmp_path / "dmt.log"
    fake_dmt = write_fake_dmt(tmp_path, log_path, template_path)
    monkeypatch.setenv("FACTPULL_DMT", str(fake_dmt))

    capsys.readouterr()
    code = build_task.main(["build", "--workspace", str(workspace)])
    captured = capsys.readouterr()

    assert code == 0, captured.err
    out_lines = captured.out.splitlines()
    assert len(out_lines) >= 4, captured.out
    assert out_lines[0] == "Read 0 table(s) from 0 source(s); skipped 0 source(s) of other kinds"
    assert out_lines[1] == (
        "Read 1 conversation(s) with 1 message(s) from 1 source(s); 0 fact(s) kept, 0 rejected"
    )
    assert out_lines[2] == "Discrepancies: 0 open, 0 accepted, 0 resolved"
    assert out_lines[3].startswith("Model: 17 entities, 15 relationships -> "), out_lines[3]

    con = duckdb.connect(str(duckdb_path), read_only=True)
    try:
        rows = con.execute('SELECT "text" FROM main.message').fetchall()
    finally:
        con.close()
    assert rows == [("We ship Friday.",)]

    log_lines = [line for line in log_path.read_text(encoding="utf-8").splitlines() if line]
    positions = []
    start = 0
    for cmd in ["compile", "plan", "apply", "test"]:
        assert cmd in log_lines[start:], log_lines
        idx = log_lines.index(cmd, start)
        positions.append(idx)
        start = idx + 1
    assert positions == sorted(positions)