# hotdocs-criterion: sha256:c1deb1486543bca1f94c32a2b402a33853d3d658d972dc6d9d1bdf7c96924893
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


CLAUDE_OUTPUT = (
    '{"type": "result", "is_error": false, "structured_output": {"facts": ['
    '{"kind": "entity", "entity_type": "decision", "entity_name": "ship Friday", '
    '"quote": "ship Friday", "confidence": 0.9}, '
    '{"kind": "entity", "entity_type": "risk", "entity_name": "x", '
    '"quote": "absent", "confidence": 0.9}, '
    '{"kind": "entity", "entity_type": "risk", "entity_name": "y", '
    '"quote": "Friday", "confidence": 0.1}]}}'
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


def gen_dir():
    return next(p for p in Path(build_task.__file__).resolve().parents if p.name == "gen")


def load_dependency(slug):
    module_name = slug.replace("-", "_")
    base = gen_dir() / slug
    flat = base / (module_name + ".py")
    path = flat if flat.is_file() else base / module_name / "__init__.py"
    existing = sys.modules.get(module_name)
    if existing is not None and getattr(existing, "__file__", None):
        if Path(existing.__file__).resolve() == path.resolve():
            return existing
    return load_module(str(path), module_name)


def make_executable(path):
    mode = os.stat(path).st_mode
    os.chmod(path, mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)


def duck_type(logical):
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
        return "FLOAT"
    return "VARCHAR"


def write_claude_script(tmp_path):
    path = tmp_path / "fake_claude.py"
    src = (
        "#!" + sys.executable + "\n"
        "import sys\n"
        "try:\n"
        "    sys.stdin.read()\n"
        "except Exception:\n"
        "    pass\n"
        "sys.stdout.write(" + repr(CLAUDE_OUTPUT) + " + '\\n')\n"
        "sys.exit(0)\n"
    )
    path.write_text(src, encoding="utf-8")
    make_executable(path)
    return path


def write_dmt_script(tmp_path):
    path = tmp_path / "fake_dmt.py"
    log = tmp_path / "dmt.log"
    template = tmp_path / "template.duckdb"
    src = (
        "#!" + sys.executable + "\n"
        "import os\n"
        "import shutil\n"
        "import sys\n"
        "LOG = " + repr(str(log)) + "\n"
        "TEMPLATE = " + repr(str(template)) + "\n"
        "arg = sys.argv[1] if len(sys.argv) > 1 else ''\n"
        "with open(LOG, 'a', encoding='utf-8') as f:\n"
        "    f.write(arg + '\\n')\n"
        "if arg == 'apply' and os.path.exists(TEMPLATE):\n"
        "    dest = None\n"
        "    with open('profiles.yml', encoding='utf-8') as f:\n"
        "        for line in f:\n"
        "            s = line.strip()\n"
        "            if s.startswith('path:'):\n"
        "                dest = s[len('path:'):].strip().strip(\"'\\\"\")\n"
        "    if dest:\n"
        "        shutil.copyfile(TEMPLATE, dest)\n"
        "if arg == 'test':\n"
        "    print('Tests: 1 passed, 0 failed, 0 errored')\n"
        "sys.exit(0)\n"
    )
    path.write_text(src, encoding="utf-8")
    make_executable(path)
    return path


def build_template(tmp_path, vtt_path):
    conversation_pipeline = load_dependency("conversation-pipeline")
    data = vtt_path.read_bytes()
    source = types.SimpleNamespace(
        source_id="sources/standup.vtt",
        kind="text",
        path=str(vtt_path),
        content_hash=hashlib.sha256(data).hexdigest(),
        media_type="text/vtt",
        meta={},
    )
    ledger_dir = tmp_path / "template-ledger"
    ledger_dir.mkdir()
    result = conversation_pipeline.build_conversations(
        [source],
        model="m",
        passes=2,
        ledger_dir=str(ledger_dir),
        now="2026-01-01T00:00:00Z",
        repo_root=str(gen_dir().parent),
    )
    model = field(result, "model")
    template = tmp_path / "template.duckdb"
    con = duckdb.connect(str(template))
    try:
        for entity in field(model, "entity_types"):
            name = field(entity, "name")
            cols = []
            for f in field(entity, "fields"):
                cols.append('"' + field(f, "name") + '" ' + duck_type(field(f, "type")))
            con.execute('CREATE TABLE "main"."' + name + '" (' + ", ".join(cols) + ")")
    finally:
        con.close()
    return template


def test_ac_build_007_two_passes_rejections_and_discrepancies(tmp_path, monkeypatch, capsys):
    w = tmp_path / "w"
    (w / "sources").mkdir(parents=True)
    vtt = w / "sources" / "standup.vtt"
    vtt.write_bytes(VTT_TEXT.encode("utf-8"))

    duckdb_path = tmp_path / "out.duckdb"
    toml = (
        "[sources]\n"
        "paths = [\"sources\"]\n"
        "\n"
        "[model]\n"
        "provider = \"anthropic\"\n"
        "\n"
        "[output]\n"
        "target = \"duckdb\"\n"
        "duckdb_path = " + json.dumps(str(duckdb_path)) + "\n"
    )
    (w / "factpull.toml").write_text(toml, encoding="utf-8")

    claude = write_claude_script(tmp_path)
    dmt = write_dmt_script(tmp_path)
    monkeypatch.setenv("FACTPULL_CLAUDE", str(claude))
    monkeypatch.setenv("FACTPULL_DMT", str(dmt))

    build_template(tmp_path, vtt)
    capsys.readouterr()

    rc = build_task.main(["build", "--workspace", str(w)], repo_root=str(gen_dir().parent))
    captured = capsys.readouterr()
    lines = captured.out.splitlines()
    diag = "rc=" + repr(rc) + "\nstdout:\n" + captured.out + "\nstderr:\n" + captured.err

    assert (
        "Read 1 conversation(s) with 1 message(s) from 1 source(s); "
        "1 fact(s) kept, 2 rejected (low_confidence 1, span_not_found 1)"
    ) in lines, diag
    assert "Discrepancies: 0 open, 0 accepted, 0 resolved" in lines, diag

    runs_path = w / ".factpull" / "ledger" / "runs.jsonl"
    assert runs_path.is_file(), diag
    runs = [json.loads(line) for line in runs_path.read_text(encoding="utf-8").splitlines() if line.strip()]
    assert len(runs) == 2, repr(runs)
    assert sorted(field(r, "pass_no") for r in runs) == [1, 2], repr(runs)