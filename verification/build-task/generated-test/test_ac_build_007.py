# hotdocs-criterion: sha256:03fb2eb89ed802aac9cd7550a7d19e303e96d1cef9e0edbe552bef4f827bc8c9
import hashlib
import importlib.util
import json
import os
import re
import stat
import sys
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


class _Src:
    def __init__(self, source_id, path, media_type, content_hash):
        self.source_id = source_id
        self.path = path
        self.media_type = media_type
        self.content_hash = content_hash
        self.kind = "text"
        self.meta = {}


def _duckdb_type(logical):
    t = logical.strip()
    low = t.lower()
    if low == "string" or low.startswith("string("):
        return "VARCHAR"
    if low == "bigint":
        return "BIGINT"
    m = re.fullmatch(r"decimal\((\d+)\s*,\s*(\d+)\)", low)
    if m:
        return "DECIMAL(" + m.group(1) + "," + m.group(2) + ")"
    if low == "timestamp_tz":
        return "TIMESTAMPTZ"
    if low == "integer":
        return "INTEGER"
    if low == "smallint":
        return "SMALLINT"
    if low == "boolean":
        return "BOOLEAN"
    if low == "date":
        return "DATE"
    if low == "timestamp":
        return "TIMESTAMP"
    if low == "float64":
        return "DOUBLE"
    if low == "float32":
        return "REAL"
    return "VARCHAR"


def _make_exe(path, text):
    path.write_text(text, encoding="utf-8")
    path.chmod(path.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)


def test_ac_build_007(tmp_path, monkeypatch, capsys):
    import duckdb

    monkeypatch.chdir(tmp_path)

    # Workspace
    w = tmp_path / "ws"
    (w / "sources").mkdir(parents=True)
    vtt_bytes = "WEBVTT\n\n00:00:01.000 --> 00:00:02.000\n<v Ada>We ship Friday.\n".encode("utf-8")
    vtt_path = w / "sources" / "standup.vtt"
    vtt_path.write_bytes(vtt_bytes)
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
        "duckdb_path = " + json.dumps(str(duckdb_path)) + "\n"
    )
    (w / "factpull.toml").write_text(toml, encoding="utf-8")

    # Fake Claude
    payload = json.dumps({
        "type": "result",
        "is_error": False,
        "structured_output": {"facts": [
            {"kind": "entity", "entity_type": "decision", "entity_name": "ship Friday",
             "quote": "ship Friday", "confidence": 0.9},
            {"kind": "entity", "entity_type": "risk", "entity_name": "x",
             "quote": "absent", "confidence": 0.9},
            {"kind": "entity", "entity_type": "risk", "entity_name": "y",
             "quote": "Friday", "confidence": 0.1},
        ]},
    })
    claude = tmp_path / "fake_claude.py"
    _make_exe(claude, (
        "#!" + sys.executable + "\n"
        "import sys\n"
        "sys.stdout.write(" + repr(payload) + ")\n"
        "sys.stdout.write('\\n')\n"
        "sys.stdout.flush()\n"
        "sys.exit(0)\n"
    ))
    monkeypatch.setenv("FACTPULL_CLAUDE", str(claude))

    # Fake dmt
    template = tmp_path / "template.duckdb"
    dmt_log = tmp_path / "dmt.log"
    dmt = tmp_path / "fake_dmt.py"
    _make_exe(dmt, (
        "#!" + sys.executable + "\n"
        "import os, re, shutil, sys\n"
        "LOG = " + repr(str(dmt_log)) + "\n"
        "TEMPLATE = " + repr(str(template)) + "\n"
        "cmd = sys.argv[1] if len(sys.argv) > 1 else ''\n"
        "with open(LOG, 'a', encoding='utf-8') as f:\n"
        "    f.write(cmd + '\\n')\n"
        "if cmd == 'apply' and os.path.exists(TEMPLATE):\n"
        "    with open('profiles.yml', encoding='utf-8') as f:\n"
        "        text = f.read()\n"
        "    m = re.search(r'^\\s*path:\\s*(.+?)\\s*$', text, re.M)\n"
        "    p = m.group(1)\n"
        "    if p[:1] in ('\"', \"'\") and p[-1:] == p[:1]:\n"
        "        p = p[1:-1]\n"
        "    shutil.copyfile(TEMPLATE, p)\n"
        "if cmd == 'test':\n"
        "    print('Tests: 1 passed, 0 failed, 0 errored')\n"
        "sys.exit(0)\n"
    ))
    monkeypatch.setenv("FACTPULL_DMT", str(dmt))

    # Template DuckDB built from the conversation model
    gen = next(p for p in Path(build_task.__file__).resolve().parents if p.name == "gen")
    base = gen / "conversation-pipeline"
    cp_path = base / "conversation_pipeline.py"
    if not cp_path.is_file():
        cp_path = base / "conversation_pipeline" / "__init__.py"
    cp = load_module(str(cp_path), "conversation_pipeline")

    src = _Src("sources/standup.vtt", str(vtt_path), "text/vtt",
               hashlib.sha256(vtt_bytes).hexdigest())
    scratch_ledger = tmp_path / "scratch_ledger"
    scratch_ledger.mkdir()
    scratch_cache = tmp_path / "scratch_cache"
    scratch_cache.mkdir()
    conv = cp.build_conversations(
        [src], model="m", cache_dir=str(scratch_cache), passes=2,
        ledger_dir=str(scratch_ledger), now="2026-01-01T00:00:00Z",
    )
    model = field(conv, "model")
    con = duckdb.connect(str(template))
    try:
        for et in field(model, "entity_types"):
            cols = []
            for f in field(et, "fields"):
                cols.append('"' + field(f, "name") + '" ' + _duckdb_type(field(f, "type")))
            con.execute('CREATE TABLE "main"."' + field(et, "name") + '" (' + ", ".join(cols) + ")")
    finally:
        con.close()

    capsys.readouterr()

    rc = build_task.main(["build", "--workspace", str(w)])
    out = capsys.readouterr()
    lines = out.out.splitlines()

    assert (
        "Read 1 conversation(s) with 1 message(s) from 1 source(s); 1 fact(s) kept, 2 rejected "
        "(low_confidence 1, span_not_found 1)"
    ) in lines, (rc, out.out, out.err)
    assert "Discrepancies: 0 open, 0 accepted, 0 resolved" in lines, (rc, out.out, out.err)

    runs_path = w / ".factpull" / "ledger" / "runs.jsonl"
    assert runs_path.is_file(), (rc, out.out, out.err)
    runs = [json.loads(line) for line in runs_path.read_text(encoding="utf-8").splitlines() if line.strip()]
    assert len(runs) == 2, runs
    assert sorted(field(r, "pass_no") for r in runs) == [1, 2], runs