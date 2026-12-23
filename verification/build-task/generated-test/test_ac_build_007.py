# hotdocs-criterion: sha256:666dbd94b35c45064568c54df5dfbf25a193c2e37da970e32827a0c0d6a86588
import hashlib
import importlib.util
import json
import os
import stat
import sys
import tempfile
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


CLAUDE_REPLY = json.dumps({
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

VTT = "WEBVTT\n\n00:00:01.000 --> 00:00:02.000\n<v Ada>We ship Friday.\n"


def make_executable(path):
    path.chmod(path.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)


def write_fake_claude(path):
    text = (
        "#!" + sys.executable + "\n"
        "import sys\n"
        "sys.stdout.write(" + repr(CLAUDE_REPLY) + " + '\\n')\n"
        "sys.stdout.flush()\n"
        "sys.exit(0)\n"
    )
    path.write_text(text, encoding="utf-8")
    make_executable(path)


def write_fake_dmt(path, log_path, template_path):
    text = (
        "#!" + sys.executable + "\n"
        "import os\n"
        "import shutil\n"
        "import sys\n"
        "arg = sys.argv[1] if len(sys.argv) > 1 else ''\n"
        "with open(" + repr(str(log_path)) + ", 'a', encoding='utf-8') as f:\n"
        "    f.write(arg + '\\n')\n"
        "if arg == 'apply':\n"
        "    tpl = " + repr(str(template_path)) + "\n"
        "    if os.path.exists(tpl) and os.path.exists('profiles.yml'):\n"
        "        target = None\n"
        "        with open('profiles.yml', encoding='utf-8') as f:\n"
        "            for line in f:\n"
        "                s = line.strip()\n"
        "                if s.startswith('path:'):\n"
        "                    target = s[len('path:'):].strip()\n"
        "                    target = target.strip(" + repr("'\"") + ")\n"
        "                    break\n"
        "        if target:\n"
        "            shutil.copyfile(tpl, target)\n"
        "if arg == 'test':\n"
        "    print('Tests: 1 passed, 0 failed, 0 errored')\n"
        "sys.exit(0)\n"
    )
    path.write_text(text, encoding="utf-8")
    make_executable(path)


def duck_type(logical):
    t = str(logical).strip()
    base = t.split("(")[0].strip().lower()
    if base == "string":
        return "VARCHAR"
    if base == "bigint":
        return "BIGINT"
    if base == "decimal":
        return "DECIMAL" + t[len("decimal"):]
    if base == "timestamp_tz":
        return "TIMESTAMPTZ"
    if base == "timestamp":
        return "TIMESTAMP"
    if base == "integer":
        return "INTEGER"
    if base == "smallint":
        return "SMALLINT"
    if base == "boolean":
        return "BOOLEAN"
    if base == "date":
        return "DATE"
    if base == "float32":
        return "FLOAT"
    if base == "float64":
        return "DOUBLE"
    return "VARCHAR"


def quote_ident(name):
    return '"' + str(name).replace('"', '""') + '"'


def test_ac_build_007_conversation_counts_and_two_ledger_runs(tmp_path, monkeypatch, capsys):
    import duckdb

    w = tmp_path / "w"
    (w / "sources").mkdir(parents=True)
    vtt_path = w / "sources" / "standup.vtt"
    vtt_path.write_bytes(VTT.encode("utf-8"))

    duckdb_path = tmp_path / "factpull.duckdb"
    toml = (
        "[sources]\n"
        "paths = ['sources']\n"
        "\n"
        "[model]\n"
        "provider = 'anthropic'\n"
        "extract_model = 'm'\n"
        "\n"
        "[output]\n"
        "duckdb_path = " + repr(str(duckdb_path)) + "\n"
    )
    (w / "factpull.toml").write_text(toml, encoding="utf-8")

    claude = tmp_path / "fake_claude"
    write_fake_claude(claude)
    monkeypatch.setenv("FACTPULL_CLAUDE", str(claude))

    dmt_log = tmp_path / "dmt.log"
    template = tmp_path / "template.duckdb"
    dmt = tmp_path / "fake_dmt"
    write_fake_dmt(dmt, dmt_log, template)
    monkeypatch.setenv("FACTPULL_DMT", str(dmt))

    # Compute the conversation model the build will name, from the same facts.
    gen = next(p for p in Path(build_task.__file__).resolve().parents if p.name == "gen")
    base = gen / "conversation-pipeline"
    cp_path = (base / "conversation_pipeline.py") if (base / "conversation_pipeline.py").is_file() \
        else (base / "conversation_pipeline" / "__init__.py")
    if "conversation_pipeline" in sys.modules and \
            getattr(sys.modules["conversation_pipeline"], "__file__", None) and \
            Path(sys.modules["conversation_pipeline"].__file__).resolve() == cp_path.resolve():
        conversation_pipeline = sys.modules["conversation_pipeline"]
    else:
        conversation_pipeline = load_module(str(cp_path), "conversation_pipeline")

    source = types.SimpleNamespace(
        source_id="sources/standup.vtt",
        kind="text",
        path=str(vtt_path),
        content_hash=hashlib.sha256(vtt_path.read_bytes()).hexdigest(),
        media_type="text/vtt",
        meta={},
    )
    ledger_tmp = tempfile.mkdtemp(dir=str(tmp_path))
    conv = conversation_pipeline.build_conversations(
        [source],
        model="m",
        passes=2,
        ledger_dir=ledger_tmp,
        now="2026-01-01T00:00:00Z",
    )
    conv_model = field(conv, "model")

    con = duckdb.connect(str(template))
    try:
        for et in field(conv_model, "entity_types"):
            cols = []
            for f in field(et, "fields"):
                cols.append(quote_ident(field(f, "name")) + " " + duck_type(field(f, "type")))
            con.execute(
                "CREATE TABLE main." + quote_ident(field(et, "name")) + " (" + ", ".join(cols) + ")"
            )
    finally:
        con.close()

    capsys.readouterr()
    code = build_task.main(["build", "--workspace", str(w)])
    out, err = capsys.readouterr()
    lines = out.splitlines()

    read_line = ("Read 1 conversation(s) with 1 message(s) from 1 source(s); 1 fact(s) kept, "
                 "2 rejected (low_confidence 1, span_not_found 1)")
    disc_line = "Discrepancies: 0 open, 0 accepted, 0 resolved"
    assert read_line in lines, "exit " + repr(code) + "\nstdout:\n" + out + "\nstderr:\n" + err
    assert disc_line in lines, "exit " + repr(code) + "\nstdout:\n" + out + "\nstderr:\n" + err

    runs_path = w / ".factpull" / "ledger" / "runs.jsonl"
    assert runs_path.is_file(), "stderr:\n" + err
    runs = [json.loads(line) for line in runs_path.read_text(encoding="utf-8").splitlines() if line.strip()]
    assert len(runs) == 2, runs
    assert sorted(field(r, "pass_no") for r in runs) == [1, 2], runs