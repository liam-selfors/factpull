# hotdocs-criterion: sha256:ebd69c71163be309835cb7ff2ca7eb3861cd283a57352b5f93bd6da24784dc85
import importlib.util
import json
import os
import re
import stat
import sys
import types as pytypes
from pathlib import Path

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


def _load_dep(slug):
    gen = _gen_dir()
    module_name = slug.replace("-", "_")
    base = gen / slug
    path = base / (module_name + ".py")
    if not path.is_file():
        path = base / module_name / "__init__.py"
    existing = sys.modules.get(module_name)
    if existing is not None and getattr(existing, "__file__", None):
        if os.path.realpath(existing.__file__) == os.path.realpath(str(path)):
            return existing
    return load_module(str(path), module_name)


def _duckdb_type(logical):
    t = logical.strip().lower()
    if t == "string" or t.startswith("string("):
        return "VARCHAR"
    if t == "bigint":
        return "BIGINT"
    m = re.match(r"^decimal\((\d+)\s*,\s*(\d+)\)$", t)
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
    if t == "float64":
        return "DOUBLE"
    if t == "float32":
        return "REAL"
    return "VARCHAR"


def _write_executable(path, text):
    path.write_text(text, encoding="utf-8")
    path.chmod(path.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)


CLAUDE_OUTPUT = (
    '{"type": "result", "is_error": false, "structured_output": {"facts": ['
    '{"kind": "entity", "entity_type": "decision", "entity_name": "ship Friday", '
    '"quote": "ship Friday", "confidence": 0.9}, '
    '{"kind": "entity", "entity_type": "risk", "entity_name": "x", '
    '"quote": "absent", "confidence": 0.9}, '
    '{"kind": "entity", "entity_type": "risk", "entity_name": "y", '
    '"quote": "Friday", "confidence": 0.1}]}}'
)

VTT = "WEBVTT\n\n00:00:01.000 --> 00:00:02.000\n<v Ada>We ship Friday.\n"


def test_ac_build_007_conversation_read_line_with_rejections(tmp_path, monkeypatch, capsys):
    # Sanity: the literal is valid JSON
    json.loads(CLAUDE_OUTPUT)

    workspace = tmp_path / "w"
    sources = workspace / "sources"
    sources.mkdir(parents=True)
    vtt_path = sources / "standup.vtt"
    vtt_path.write_bytes(VTT.encode("utf-8"))

    duckdb_path = tmp_path / "factpull.duckdb"
    toml = (
        "[model]\n"
        + "provider = " + repr("anthropic") + "\n"
        + "\n[output]\n"
        + "duckdb_path = " + repr(str(duckdb_path)) + "\n"
    )
    (workspace / "factpull.toml").write_text(toml, encoding="utf-8")

    # Fake claude: prints the fixed result and exits 0
    claude = tmp_path / "fake_claude"
    _write_executable(
        claude,
        "#!" + sys.executable + "\n"
        + "import sys\n"
        + "sys.stdout.write(" + repr(CLAUDE_OUTPUT) + " + '\\n')\n"
        + "sys.stdout.flush()\n"
        + "sys.exit(0)\n",
    )

    # Fake dmt
    dmt_log = tmp_path / "dmt.log"
    dmt = tmp_path / "fake_dmt"
    _write_executable(
        dmt,
        "#!" + sys.executable + "\n"
        + "import sys\n"
        + "arg = sys.argv[1] if len(sys.argv) > 1 else ''\n"
        + "with open(" + repr(str(dmt_log)) + ", 'a', encoding='utf-8') as f:\n"
        + "    f.write(arg + '\\n')\n"
        + "if arg == 'test':\n"
        + "    print(" + repr("Tests: 1 passed, 0 failed, 0 errored") + ")\n"
        + "sys.exit(0)\n",
    )

    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    monkeypatch.setenv("FACTPULL_CLAUDE", str(claude))
    monkeypatch.setenv("FACTPULL_DMT", str(dmt))

    # Build the conversation model the same way, with model "m", to create tables
    gen = _gen_dir()
    conversation_pipeline = _load_dep("conversation-pipeline")
    source = pytypes.SimpleNamespace(
        source_id="sources/standup.vtt",
        kind="text",
        path=str(vtt_path),
        content_hash="0" * 64,
        media_type="text/vtt",
        meta={},
    )
    probe_cache = tmp_path / "probe_cache"
    built = conversation_pipeline.build_conversations(
        [source],
        model="m",
        cache_dir=str(probe_cache),
        max_chars=6000,
        min_confidence=0.5,
        reserved=[],
        repo_root=str(gen.parent),
    )
    conv_model = field(built, "model")

    import duckdb

    con = duckdb.connect(str(duckdb_path))
    try:
        for entity in field(conv_model, "entity_types"):
            cols = []
            for f in field(entity, "fields"):
                cols.append(
                    '"' + field(f, "name") + '" ' + _duckdb_type(field(f, "type"))
                )
            con.execute(
                'CREATE TABLE IF NOT EXISTS "main"."' + field(entity, "name") + '" ('
                + ", ".join(cols) + ")"
            )
    finally:
        con.close()

    capsys.readouterr()
    build_task.main(["build", "--workspace", str(workspace)])
    out = capsys.readouterr().out

    expected = (
        "Read 1 conversation(s) with 1 message(s) from 1 source(s); "
        "1 fact(s) kept, 2 rejected (low_confidence 1, span_not_found 1)"
    )
    assert expected in out.splitlines(), out