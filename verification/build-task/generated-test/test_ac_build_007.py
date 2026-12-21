# hotdocs-criterion: sha256:f36f003038a76ec6fc5cb0feb7f1b15e5e12c2ab123e506ca3bcf8cd58a7db35
import datetime
import hashlib
import importlib.util
import json
import os
import stat
import sys
import types
from pathlib import Path

import duckdb

import build_task


REPLY = json.dumps(
    {
        "type": "result",
        "is_error": False,
        "structured_output": {
            "facts": [
                {
                    "kind": "entity",
                    "entity_type": "decision",
                    "entity_name": "ship Friday",
                    "quote": "ship Friday",
                    "confidence": 0.9,
                },
                {
                    "kind": "entity",
                    "entity_type": "risk",
                    "entity_name": "x",
                    "quote": "absent",
                    "confidence": 0.9,
                },
                {
                    "kind": "entity",
                    "entity_type": "risk",
                    "entity_name": "y",
                    "quote": "Friday",
                    "confidence": 0.1,
                },
            ]
        },
    }
)

VTT_TEXT = "WEBVTT\n\n00:00:01.000 --> 00:00:02.000\n<v Ada>We ship Friday.\n"


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def tool_root():
    gen = next(p for p in Path(build_task.__file__).resolve().parents if p.name == "gen")
    return gen.parent


def load_dependency(slug):
    module_name = slug.replace("-", "_")
    base = tool_root() / "gen" / slug
    flat = base / (module_name + ".py")
    path = flat if flat.is_file() else base / module_name / "__init__.py"
    existing = sys.modules.get(module_name)
    if existing is not None and getattr(existing, "__file__", None):
        if Path(existing.__file__).resolve() == path.resolve():
            return existing
    return load_module(str(path), module_name)


def duck_type(logical):
    t = logical.strip()
    if t.startswith("string"):
        return "VARCHAR"
    if t == "bigint":
        return "BIGINT"
    if t.startswith("decimal"):
        return "DECIMAL" + t[len("decimal"):]
    if t == "timestamp_tz":
        return "TIMESTAMPTZ"
    fallback = {
        "integer": "INTEGER",
        "smallint": "SMALLINT",
        "boolean": "BOOLEAN",
        "date": "DATE",
        "timestamp": "TIMESTAMP",
        "float64": "DOUBLE",
        "float32": "FLOAT",
        "json": "VARCHAR",
    }
    return fallback.get(t, "VARCHAR")


def quote_ident(name):
    return '"' + name.replace('"', '""') + '"'


def write_executable(path, text):
    path.write_text(text, encoding="utf-8")
    path.chmod(path.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)


def test_ac_build_007(tmp_path, monkeypatch, capsys):
    # Workspace with one transcript source.
    w = tmp_path / "ws"
    sources_dir = w / "sources"
    sources_dir.mkdir(parents=True)
    vtt_path = sources_dir / "standup.vtt"
    vtt_path.write_text(VTT_TEXT, encoding="utf-8")

    db_path = tmp_path / "factpull.duckdb"
    toml_text = (
        "[model]\n"
        "provider = \"anthropic\"\n"
        "\n"
        "[extract]\n"
        "passes = 2\n"
        "\n"
        "[output]\n"
        "duckdb_path = " + json.dumps(str(db_path)) + "\n"
    )
    (w / "factpull.toml").write_text(toml_text, encoding="utf-8")

    # Fake claude CLI.
    claude_path = tmp_path / "fake_claude"
    claude_src = (
        "#!" + sys.executable + "\n"
        "import sys\n"
        "sys.stdout.write(" + repr(REPLY + "\n") + ")\n"
        "sys.stdout.flush()\n"
        "sys.exit(0)\n"
    )
    write_executable(claude_path, claude_src)

    # Fake dmt.
    dmt_log = tmp_path / "dmt.log"
    dmt_path = tmp_path / "fake_dmt"
    dmt_src = (
        "#!" + sys.executable + "\n"
        "import sys\n"
        "arg = sys.argv[1] if len(sys.argv) > 1 else ''\n"
        "with open(" + repr(str(dmt_log)) + ", 'a') as f:\n"
        "    f.write(arg + " + repr("\n") + ")\n"
        "if arg == 'test':\n"
        "    print(" + repr("Tests: 1 passed, 0 failed, 0 errored") + ")\n"
        "sys.exit(0)\n"
    )
    write_executable(dmt_path, dmt_src)

    monkeypatch.setenv("FACTPULL_CLAUDE", str(claude_path))
    monkeypatch.setenv("FACTPULL_DMT", str(dmt_path))
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test-key")

    # Build the conversation model the same way, to create its tables.
    pipeline = load_dependency("conversation-pipeline")
    content_hash = hashlib.sha256(vtt_path.read_bytes()).hexdigest()
    source = types.SimpleNamespace(
        source_id="sources/standup.vtt",
        kind="text",
        path=str(vtt_path),
        content_hash=content_hash,
        media_type="text/vtt",
        meta={},
    )
    fixture_ledger = tmp_path / "fixture_ledger"
    fixture_ledger.mkdir()
    fixture_cache = tmp_path / "fixture_cache"
    now = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    conv = pipeline.build_conversations(
        [source],
        model="m",
        cache_dir=str(fixture_cache),
        max_chars=6000,
        min_confidence=0.5,
        reserved=[],
        passes=2,
        ledger_dir=str(fixture_ledger),
        now=now,
        tables=[],
        repo_root=str(tool_root()),
    )
    conv_model = field(conv, "model")

    con = duckdb.connect(str(db_path))
    try:
        for entity in field(conv_model, "entity_types"):
            cols = []
            for f in field(entity, "fields"):
                cols.append(quote_ident(field(f, "name")) + " " + duck_type(field(f, "type")))
            con.execute(
                "CREATE TABLE IF NOT EXISTS main." + quote_ident(field(entity, "name"))
                + " (" + ", ".join(cols) + ")"
            )
    finally:
        con.close()

    capsys.readouterr()

    build_task.main(["build", "--workspace", str(w)])

    out = capsys.readouterr().out
    lines = out.splitlines()
    assert (
        "Read 1 conversation(s) with 1 message(s) from 1 source(s); 1 fact(s) kept, 2 rejected "
        "(low_confidence 1, span_not_found 1)"
    ) in lines, out
    assert "Discrepancies: 0 open, 0 accepted, 0 resolved" in lines, out

    runs_path = w / ".factpull" / "ledger" / "runs.jsonl"
    assert runs_path.is_file()
    runs = [
        json.loads(line)
        for line in runs_path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    assert len(runs) == 2, runs
    assert sorted(field(r, "pass_no") for r in runs) == [1, 2]