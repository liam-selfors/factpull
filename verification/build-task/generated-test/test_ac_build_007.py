# hotdocs-criterion: sha256:0670b7d9d74aea8ede850f16d9771cec96ffc494ea2662bfc4ae94eaaf93da88
import hashlib
import importlib.util
import json
import os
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

CLAUDE_REPLY = (
    '{"type": "result", "is_error": false, "structured_output": {"facts": ['
    '{"kind": "entity", "entity_type": "decision", "entity_name": "ship Friday", '
    '"quote": "ship Friday", "confidence": 0.9}, '
    '{"kind": "entity", "entity_type": "risk", "entity_name": "x", '
    '"quote": "absent", "confidence": 0.9}, '
    '{"kind": "entity", "entity_type": "risk", "entity_name": "y", '
    '"quote": "Friday", "confidence": 0.1}]}}'
)


def _gen_dir():
    return next(p for p in Path(build_task.__file__).resolve().parents if p.name == "gen")


def _load_conversation_pipeline():
    base = _gen_dir() / "conversation-pipeline"
    flat = base / "conversation_pipeline.py"
    path = flat if flat.is_file() else base / "conversation_pipeline" / "__init__.py"
    return load_module(str(path), "conversation_pipeline")


def _duckdb_type(logical):
    t = logical.strip()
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
    if low in ("integer", "smallint"):
        return "INTEGER" if low == "integer" else "SMALLINT"
    if low == "boolean":
        return "BOOLEAN"
    if low == "date":
        return "DATE"
    if low in ("float64", "float32"):
        return "DOUBLE"
    return "VARCHAR"


def _write_executable(path, text):
    path.write_text(text, encoding="utf-8")
    os.chmod(str(path), 0o755)


def test_ac_build_007(tmp_path, monkeypatch, capsys):
    repo_root = str(_gen_dir().parent)

    # Fake claude CLI.
    claude = tmp_path / "fake_claude.py"
    claude_src = (
        "#!" + sys.executable + "\n"
        "import sys\n"
        "try:\n"
        "    sys.stdin.read()\n"
        "except Exception:\n"
        "    pass\n"
        "sys.stdout.write(" + repr(CLAUDE_REPLY) + " + '\\n')\n"
        "sys.exit(0)\n"
    )
    _write_executable(claude, claude_src)

    # Fake dmt.
    dmt_log = tmp_path / "dmt.log"
    dmt = tmp_path / "fake_dmt.py"
    dmt_src = (
        "#!" + sys.executable + "\n"
        "import sys\n"
        "arg = sys.argv[1] if len(sys.argv) > 1 else ''\n"
        "with open(" + repr(str(dmt_log)) + ", 'a', encoding='utf-8') as f:\n"
        "    f.write(arg + '\\n')\n"
        "if arg == 'test':\n"
        "    print(" + repr("Tests: 1 passed, 0 failed, 0 errored") + ")\n"
        "sys.exit(0)\n"
    )
    _write_executable(dmt, dmt_src)

    monkeypatch.setenv("FACTPULL_CLAUDE", str(claude))
    monkeypatch.setenv("FACTPULL_DMT", str(dmt))
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)

    # Workspace.
    w = tmp_path / "ws"
    sources_dir = w / "sources"
    sources_dir.mkdir(parents=True)
    vtt = sources_dir / "standup.vtt"
    vtt.write_bytes(VTT_TEXT.encode("utf-8"))
    duckdb_path = tmp_path / "factpull.duckdb"
    toml = (
        "[sources]\n"
        "paths = [\"sources\"]\n"
        "\n"
        "[model]\n"
        "provider = \"anthropic\"\n"
        "extract_model = \"m\"\n"
        "\n"
        "[extract]\n"
        "passes = 2\n"
        "\n"
        "[output]\n"
        "duckdb_path = " + json.dumps(duckdb_path.as_posix()) + "\n"
    )
    (w / "factpull.toml").write_text(toml, encoding="utf-8")

    # Build the conversation model the same way, to create its tables.
    cp = _load_conversation_pipeline()
    source = types.SimpleNamespace(
        source_id="sources/standup.vtt",
        kind="text",
        path=str(vtt.resolve()),
        content_hash=hashlib.sha256(vtt.read_bytes()).hexdigest(),
        media_type="text/vtt",
        meta={},
    )
    ledger_dir = tmp_path / "precompute-ledger"
    ledger_dir.mkdir()
    conv = cp.build_conversations(
        [source],
        model="m",
        passes=2,
        ledger_dir=str(ledger_dir),
        now="2026-01-01T00:00:00Z",
        repo_root=repo_root,
    )
    model = field(conv, "model")

    con = duckdb.connect(str(duckdb_path))
    try:
        for et in field(model, "entity_types"):
            name = field(et, "name")
            cols = []
            for f in field(et, "fields"):
                cols.append('"' + field(f, "name") + '" ' + _duckdb_type(field(f, "type")))
            con.execute('CREATE TABLE IF NOT EXISTS "main"."' + name + '" (' + ", ".join(cols) + ")")
    finally:
        con.close()

    capsys.readouterr()

    build_task.main(["build", "--workspace", str(w)], repo_root=repo_root)

    out_lines = capsys.readouterr().out.splitlines()
    assert (
        "Read 1 conversation(s) with 1 message(s) from 1 source(s); "
        "1 fact(s) kept, 2 rejected (low_confidence 1, span_not_found 1)"
    ) in out_lines
    assert "Discrepancies: 0 open, 0 accepted, 0 resolved" in out_lines

    runs_path = w / ".factpull" / "ledger" / "runs.jsonl"
    assert runs_path.is_file()
    runs = [json.loads(line) for line in runs_path.read_text(encoding="utf-8").splitlines() if line.strip()]
    assert len(runs) == 2
    assert sorted(field(r, "pass_no") for r in runs) == [1, 2]