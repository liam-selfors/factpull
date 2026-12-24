# hotdocs-criterion: sha256:edf1266c6ef5b91e95891a6a075d727a698d92ff16731551cb442481d66140c8
import hashlib
import importlib.util
import json
import os
import stat
import sys
import types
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


PAYLOAD = (
    '{"type": "result", "is_error": false, "structured_output": {"facts": ['
    '{"kind": "entity", "entity_type": "decision", "entity_name": "ship Friday", '
    '"quote": "ship Friday", "confidence": 0.9}, '
    '{"kind": "entity", "entity_type": "risk", "entity_name": "x", '
    '"quote": "absent", "confidence": 0.9}, '
    '{"kind": "entity", "entity_type": "risk", "entity_name": "y", '
    '"quote": "Friday", "confidence": 0.1}]}}'
)

VTT = "WEBVTT\n\n00:00:01.000 --> 00:00:02.000\n<v Ada>We ship Friday.\n"


def _tool_root():
    gen = next(p for p in Path(build_task.__file__).resolve().parents if p.name == "gen")
    return gen


def _load_dependency(slug):
    gen = _tool_root()
    module_name = slug.replace("-", "_")
    base = gen / slug
    path = base / (module_name + ".py")
    if not path.is_file():
        path = base / module_name / "__init__.py"
    return load_module(str(path), module_name)


def _make_executable(path):
    mode = os.stat(path).st_mode
    os.chmod(path, mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)


def _write_claude_script(tmp_path):
    path = tmp_path / "fake_claude.py"
    lines = [
        "#!" + sys.executable,
        "import os",
        "import select",
        "import sys",
        "try:",
        "    fd = sys.stdin.fileno()",
        "    if not os.isatty(fd):",
        "        while True:",
        "            ready, _, _ = select.select([fd], [], [], 0.5)",
        "            if not ready:",
        "                break",
        "            chunk = os.read(fd, 65536)",
        "            if not chunk:",
        "                break",
        "except Exception:",
        "    pass",
        "sys.stdout.write(" + repr(PAYLOAD) + " + '\\n')",
        "sys.stdout.flush()",
        "sys.exit(0)",
        "",
    ]
    path.write_text("\n".join(lines), encoding="utf-8")
    _make_executable(path)
    return path


def _write_dmt_script(tmp_path):
    path = tmp_path / "fake_dmt.py"
    log = tmp_path / "dmt.log"
    template = tmp_path / "template.duckdb"
    lines = [
        "#!" + sys.executable,
        "import os",
        "import shutil",
        "import sys",
        "arg = sys.argv[1] if len(sys.argv) > 1 else ''",
        "with open(" + repr(str(log)) + ", 'a', encoding='utf-8') as f:",
        "    f.write(arg + '\\n')",
        "if arg == 'apply':",
        "    tpl = " + repr(str(template)),
        "    if os.path.exists(tpl) and os.path.exists('profiles.yml'):",
        "        target = None",
        "        with open('profiles.yml', encoding='utf-8') as f:",
        "            for line in f:",
        "                s = line.strip()",
        "                if s.startswith('path:'):",
        "                    target = s[len('path:'):].strip().strip(\"'\").strip('\"')",
        "        if target:",
        "            shutil.copyfile(tpl, target)",
        "if arg == 'test':",
        "    print('Tests: 1 passed, 0 failed, 0 errored')",
        "sys.exit(0)",
        "",
    ]
    path.write_text("\n".join(lines), encoding="utf-8")
    _make_executable(path)
    return path, log


def _duck_type(logical):
    t = str(logical).strip()
    low = t.lower()
    if low == "string" or low.startswith("string("):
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
        return "REAL"
    return "VARCHAR"


def _quote_ident(name):
    return '"' + str(name).replace('"', '""') + '"'


def test_ac_build_007_conversation_build_prints_counts_and_records_two_runs(tmp_path, monkeypatch, capsys):
    import duckdb

    gen = _tool_root()
    tool_root = str(gen.parent)

    # Workspace
    w = tmp_path / "ws"
    sources_dir = w / "sources"
    sources_dir.mkdir(parents=True)
    vtt_path = sources_dir / "standup.vtt"
    vtt_path.write_bytes(VTT.encode("utf-8"))
    duckdb_path = tmp_path / "factpull.duckdb"
    toml_text = (
        "[sources]\n"
        "paths = [\"sources\"]\n"
        "\n"
        "[model]\n"
        "provider = \"anthropic\"\n"
        "\n"
        "[output]\n"
        "duckdb_path = " + repr(str(duckdb_path)) + "\n"
    )
    (w / "factpull.toml").write_text(toml_text, encoding="utf-8")

    # Fake model command and fake dmt
    claude = _write_claude_script(tmp_path)
    dmt, dmt_log = _write_dmt_script(tmp_path)
    monkeypatch.setenv("FACTPULL_CLAUDE", str(claude))
    monkeypatch.setenv("FACTPULL_DMT", str(dmt))

    # Build the conversation model the way the build does, to create its tables in the template
    conversation_pipeline = _load_dependency("conversation-pipeline")
    source = types.SimpleNamespace(
        source_id="sources/standup.vtt",
        kind="text",
        path=str(vtt_path),
        content_hash=hashlib.sha256(vtt_path.read_bytes()).hexdigest(),
        media_type="text/vtt",
        meta={},
    )
    own_ledger = tmp_path / "own-ledger"
    own_ledger.mkdir()
    own_cache = tmp_path / "own-cache"
    own_cache.mkdir()
    conv = conversation_pipeline.build_conversations(
        [source],
        model="m",
        cache_dir=str(own_cache),
        passes=2,
        ledger_dir=str(own_ledger),
        now="2026-01-01T00:00:00Z",
        repo_root=tool_root,
    )
    model = field(conv, "model")
    entity_types = field(model, "entity_types")
    assert entity_types, "conversation model names no tables"

    template = tmp_path / "template.duckdb"
    con = duckdb.connect(str(template))
    try:
        for et in entity_types:
            cols = []
            for fld in field(et, "fields"):
                cols.append(_quote_ident(field(fld, "name")) + " " + _duck_type(field(fld, "type")))
            con.execute(
                "CREATE TABLE main." + _quote_ident(field(et, "name")) + " (" + ", ".join(cols) + ")"
            )
    finally:
        con.close()

    capsys.readouterr()
    code = build_task.main(["build", "--workspace", str(w)], repo_root=tool_root)
    captured = capsys.readouterr()
    lines = captured.out.splitlines()

    detail = "exit " + repr(code) + "\nstdout:\n" + captured.out + "\nstderr:\n" + captured.err
    assert (
        "Read 1 conversation(s) with 1 message(s) from 1 source(s); 1 fact(s) kept, 2 rejected "
        "(low_confidence 1, span_not_found 1)"
    ) in lines, detail
    assert "Discrepancies: 0 open, 0 accepted, 0 resolved" in lines, detail

    runs_path = w / ".factpull" / "ledger" / "runs.jsonl"
    assert runs_path.is_file(), detail
    runs = [
        json.loads(line)
        for line in runs_path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    assert len(runs) == 2, runs
    assert sorted(field(r, "pass_no") for r in runs) == [1, 2], runs