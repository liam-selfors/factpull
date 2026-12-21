# hotdocs-criterion: sha256:19424eaca88fd488653418a6629bfac75e61e449f463389e43a2d12635cf2069
import hashlib
import importlib.util
import json
import os
import stat
import sys
import types
from pathlib import Path

import build_task


VTT_TEXT = "WEBVTT\n\n00:00:01.000 --> 00:00:02.000\n<v Ada>We ship Friday.\n"

CLAUDE_PAYLOAD = {
    "type": "result",
    "is_error": False,
    "structured_output": {
        "facts": [
            {"kind": "entity", "entity_type": "decision", "entity_name": "ship Friday",
             "quote": "ship Friday", "confidence": 0.9},
            {"kind": "entity", "entity_type": "risk", "entity_name": "x",
             "quote": "absent", "confidence": 0.9},
            {"kind": "entity", "entity_type": "risk", "entity_name": "y",
             "quote": "Friday", "confidence": 0.1},
        ]
    },
}


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def _tool_gen():
    return next(p for p in Path(build_task.__file__).resolve().parents if p.name == "gen")


def _load_dependency(slug):
    gen = _tool_gen()
    module_name = slug.replace("-", "_")
    base = gen / slug
    flat = base / (module_name + ".py")
    path = flat if flat.is_file() else base / module_name / "__init__.py"
    existing = sys.modules.get(module_name)
    if existing is not None and getattr(existing, "__file__", None):
        if Path(existing.__file__).resolve() == path.resolve():
            return existing
    return load_module(str(path), module_name)


def _make_executable(path, text):
    path.write_text(text, encoding="utf-8")
    os.chmod(str(path), os.stat(str(path)).st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)


def _duck_type(logical):
    t = logical.strip()
    if t.startswith("string"):
        return "VARCHAR"
    if t == "bigint":
        return "BIGINT"
    if t.startswith("decimal"):
        return "DECIMAL" + t[len("decimal"):]
    if t == "timestamp_tz":
        return "TIMESTAMPTZ"
    if t == "timestamp":
        return "TIMESTAMP"
    if t in ("integer", "smallint"):
        return "INTEGER" if t == "integer" else "SMALLINT"
    if t == "boolean":
        return "BOOLEAN"
    if t == "date":
        return "DATE"
    if t == "float64":
        return "DOUBLE"
    if t == "float32":
        return "FLOAT"
    return "VARCHAR"


def _quote_ident(name):
    return '"' + name.replace('"', '""') + '"'


def test_ac_build_007_conversation_counts_and_two_ledger_runs(tmp_path, monkeypatch, capsys):
    import duckdb

    # Workspace with a single transcript source.
    w = tmp_path / "ws"
    sources = w / "sources"
    sources.mkdir(parents=True)
    vtt = sources / "standup.vtt"
    vtt.write_bytes(VTT_TEXT.encode("utf-8"))

    duckdb_path = tmp_path / "out.duckdb"
    toml_text = (
        "[model]\n"
        + "provider = " + repr("anthropic") + "\n"
        + "extract_model = " + repr("m") + "\n"
        + "\n"
        + "[output]\n"
        + "duckdb_path = " + repr(str(duckdb_path)) + "\n"
    )
    (w / "factpull.toml").write_text(toml_text, encoding="utf-8")

    # Fake claude executable.
    claude = tmp_path / "fake_claude"
    claude_src = (
        "#!" + sys.executable + "\n"
        + "import sys\n"
        + "sys.stdout.write(" + repr(json.dumps(CLAUDE_PAYLOAD)) + " + " + repr("\n") + ")\n"
        + "sys.stdout.flush()\n"
        + "sys.exit(0)\n"
    )
    _make_executable(claude, claude_src)
    monkeypatch.setenv("FACTPULL_CLAUDE", str(claude))

    # Fake dmt executable.
    dmt_log = tmp_path / "dmt.log"
    dmt = tmp_path / "fake_dmt"
    dmt_src = (
        "#!" + sys.executable + "\n"
        + "import sys\n"
        + "arg = sys.argv[1] if len(sys.argv) > 1 else " + repr("") + "\n"
        + "with open(" + repr(str(dmt_log)) + ", " + repr("a") + ", encoding=" + repr("utf-8") + ") as fh:\n"
        + "    fh.write(arg + " + repr("\n") + ")\n"
        + "if arg == " + repr("test") + ":\n"
        + "    sys.stdout.write(" + repr("Tests: 1 passed, 0 failed, 0 errored\n") + ")\n"
        + "sys.exit(0)\n"
    )
    _make_executable(dmt, dmt_src)
    monkeypatch.setenv("FACTPULL_DMT", str(dmt))

    # Build the conversation model the same way the build will, to create its tables.
    cp = _load_dependency("conversation-pipeline")
    probe_source = types.SimpleNamespace(
        source_id="sources/standup.vtt",
        kind="text",
        path=str(vtt),
        content_hash=hashlib.sha256(VTT_TEXT.encode("utf-8")).hexdigest(),
        media_type="text/vtt",
        meta={},
    )
    probe_ledger = tmp_path / "probe_ledger"
    probe_ledger.mkdir()
    conv = cp.build_conversations(
        [probe_source],
        model="m",
        cache_dir=None,
        max_chars=6000,
        min_confidence=0.5,
        reserved=[],
        passes=2,
        ledger_dir=str(probe_ledger),
        now="2026-01-01T00:00:00Z",
        tables=[],
        repo_root=str(_tool_gen().parent),
    )
    conv_model = field(conv, "model")

    con = duckdb.connect(str(duckdb_path))
    try:
        for entity in field(conv_model, "entity_types"):
            cols = []
            for f in field(entity, "fields"):
                cols.append(_quote_ident(field(f, "name")) + " " + _duck_type(field(f, "type")))
            con.execute(
                "CREATE TABLE IF NOT EXISTS main." + _quote_ident(field(entity, "name"))
                + " (" + ", ".join(cols) + ")"
            )
    finally:
        con.close()

    capsys.readouterr()
    rc = build_task.main(["build", "--workspace", str(w)])
    out, err = capsys.readouterr()
    lines = out.splitlines()

    assert (
        "Read 1 conversation(s) with 1 message(s) from 1 source(s); 1 fact(s) kept, 2 rejected "
        "(low_confidence 1, span_not_found 1)"
    ) in lines, "stdout:\n" + out + "\nstderr:\n" + err + "\nrc: " + repr(rc)
    assert "Discrepancies: 0 open, 0 accepted, 0 resolved" in lines, (
        "stdout:\n" + out + "\nstderr:\n" + err + "\nrc: " + repr(rc)
    )

    runs_path = w / ".factpull" / "ledger" / "runs.jsonl"
    assert runs_path.is_file(), "missing " + str(runs_path) + "\nstderr:\n" + err
    runs = [json.loads(line) for line in runs_path.read_text(encoding="utf-8").splitlines() if line.strip()]
    assert len(runs) == 2, runs
    assert sorted(int(field(r, "pass_no")) for r in runs) == [1, 2], runs