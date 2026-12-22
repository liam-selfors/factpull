# hotdocs-criterion: sha256:ae854b654f45ab5c53a6c8eb75ef34ac320765e02f404afd7bcbc22c701a9e69
import hashlib
import importlib.util
import json
import os
import stat
import sys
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


class _Src:
    def __init__(self, source_id, kind, path, content_hash, media_type):
        self.source_id = source_id
        self.kind = kind
        self.path = path
        self.content_hash = content_hash
        self.media_type = media_type
        self.meta = {}


CLAUDE_OUTPUT = (
    '{"type": "result", "is_error": false, "structured_output": {"facts": [{"kind": "entity", "entity_type": "decision",'
    ' "entity_name": "ship Friday", "quote": "ship Friday", "confidence": 0.9}, {"kind": "entity", "entity_type": "risk",'
    ' "entity_name": "x", "quote": "absent", "confidence": 0.9}, {"kind": "entity", "entity_type": "risk", "entity_name": "y",'
    ' "quote": "Friday", "confidence": 0.1}]}}'
)

VTT = "WEBVTT\n\n00:00:01.000 --> 00:00:02.000\n<v Ada>We ship Friday.\n"


def _make_executable(path):
    os.chmod(path, os.stat(path).st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)


def _duck_type(t):
    t = t.strip()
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
    if low in ("float64", "float32"):
        return "DOUBLE"
    return "VARCHAR"


def _qi(name):
    return '"' + name.replace('"', '""') + '"'


def test_ac_build_007(tmp_path, monkeypatch, capsys):
    # Workspace
    w = tmp_path / "w"
    (w / "sources").mkdir(parents=True)
    vtt_path = w / "sources" / "standup.vtt"
    vtt_path.write_bytes(VTT.encode("utf-8"))
    duckdb_path = tmp_path / "out.duckdb"
    toml = (
        "[model]\n"
        "provider = \"anthropic\"\n"
        "extract_model = \"m\"\n"
        "\n"
        "[extract]\n"
        "passes = 2\n"
        "\n"
        "[output]\n"
        "duckdb_path = " + repr(str(duckdb_path)) + "\n"
    )
    (w / "factpull.toml").write_text(toml, encoding="utf-8")

    # Fake claude
    claude = tmp_path / "fake_claude.py"
    claude.write_text(
        "#!" + sys.executable + "\n"
        "import sys\n"
        "sys.stdout.write(" + repr(CLAUDE_OUTPUT) + " + '\\n')\n"
        "sys.exit(0)\n",
        encoding="utf-8",
    )
    _make_executable(claude)

    # Fake dmt
    log_path = tmp_path / "dmt.log"
    template = tmp_path / "template.duckdb"
    dmt = tmp_path / "fake_dmt.py"
    dmt.write_text(
        "#!" + sys.executable + "\n"
        "import os\n"
        "import shutil\n"
        "import sys\n"
        "log = " + repr(str(log_path)) + "\n"
        "template = " + repr(str(template)) + "\n"
        "arg = sys.argv[1] if len(sys.argv) > 1 else ''\n"
        "with open(log, 'a') as f:\n"
        "    f.write(arg + '\\n')\n"
        "if arg == 'apply' and os.path.exists(template):\n"
        "    target = None\n"
        "    prof = os.path.join(os.getcwd(), 'profiles.yml')\n"
        "    if os.path.exists(prof):\n"
        "        with open(prof, encoding='utf-8') as f:\n"
        "            for line in f:\n"
        "                s = line.strip()\n"
        "                if s.startswith('path:'):\n"
        "                    target = s[len('path:'):].strip()\n"
        "                    if len(target) >= 2 and target[0] == target[-1] and target[0] in '\\'\"':\n"
        "                        target = target[1:-1]\n"
        "    if target:\n"
        "        shutil.copyfile(template, target)\n"
        "if arg == 'test':\n"
        "    print('Tests: 1 passed, 0 failed, 0 errored')\n"
        "sys.exit(0)\n",
        encoding="utf-8",
    )
    _make_executable(dmt)

    monkeypatch.setenv("FACTPULL_CLAUDE", str(claude))
    monkeypatch.setenv(build_task.DMT_ENV, str(dmt))
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    monkeypatch.chdir(tmp_path)

    # Build the conversation model with the real pipeline, to create the tables
    gen = next(p for p in Path(build_task.__file__).resolve().parents if p.name == "gen")
    base = gen / "conversation-pipeline"
    cp_path = base / "conversation_pipeline.py"
    if not cp_path.is_file():
        cp_path = base / "conversation_pipeline" / "__init__.py"
    cp = load_module(str(cp_path), "conversation_pipeline")

    content_hash = hashlib.sha256(vtt_path.read_bytes()).hexdigest()
    src = _Src("sources/standup.vtt", "text", str(vtt_path), content_hash, "text/vtt")
    test_ledger = tmp_path / "test_ledger"
    test_ledger.mkdir()
    test_cache = tmp_path / "test_llm"
    test_cache.mkdir()
    conv = cp.build_conversations(
        [src],
        model="m",
        cache_dir=str(test_cache),
        passes=2,
        ledger_dir=str(test_ledger),
        now="2026-01-01T00:00:00Z",
        tables=[],
        repo_root=str(tmp_path),
    )
    model = field(conv, "model")

    con = duckdb.connect(str(template))
    try:
        for et in field(model, "entity_types"):
            cols = []
            for f in field(et, "fields"):
                cols.append(_qi(field(f, "name")) + " " + _duck_type(field(f, "type")))
            con.execute(
                "CREATE TABLE IF NOT EXISTS " + _qi("main") + "." + _qi(field(et, "name"))
                + " (" + ", ".join(cols) + ")"
            )
    finally:
        con.close()

    capsys.readouterr()
    rc = build_task.main(["build", "--workspace", str(w)])
    captured = capsys.readouterr()
    lines = captured.out.splitlines()

    expected_read = (
        "Read 1 conversation(s) with 1 message(s) from 1 source(s); "
        "1 fact(s) kept, 2 rejected (low_confidence 1, span_not_found 1)"
    )
    assert expected_read in lines, (rc, captured.out, captured.err)
    assert "Discrepancies: 0 open, 0 accepted, 0 resolved" in lines, (rc, captured.out, captured.err)

    runs_path = w / ".factpull" / "ledger" / "runs.jsonl"
    assert runs_path.is_file(), (rc, captured.out, captured.err)
    runs = [json.loads(l) for l in runs_path.read_text(encoding="utf-8").splitlines() if l.strip()]
    assert len(runs) == 2, runs
    assert sorted(int(field(r, "pass_no")) for r in runs) == [1, 2], runs