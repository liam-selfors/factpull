# hotdocs-criterion: sha256:e31327b8beec0c1ae70f145f2e9eec71ea02cfcb65bfb1320b51e4bbf9387cf1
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


def tool_root():
    gen = next(p for p in Path(build_task.__file__).resolve().parents if p.name == "gen")
    return gen.parent


def load_dependency(slug):
    module_name = slug.replace("-", "_")
    base = tool_root() / "gen" / slug
    path = base / (module_name + ".py")
    if not path.is_file():
        path = base / module_name / "__init__.py"
    existing = sys.modules.get(module_name)
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and Path(existing_file).resolve() == path.resolve():
            return existing
    return load_module(str(path), module_name)


def make_executable(path):
    mode = os.stat(path).st_mode
    os.chmod(path, mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)


def duck_type(logical):
    t = logical.strip()
    if t == "string" or t.startswith("string("):
        return "VARCHAR"
    if t == "bigint":
        return "BIGINT"
    if t.startswith("decimal("):
        return "DECIMAL" + t[len("decimal"):]
    if t == "timestamp_tz":
        return "TIMESTAMPTZ"
    if t == "integer":
        return "INTEGER"
    if t == "smallint":
        return "SMALLINT"
    if t == "boolean":
        return "BOOLEAN"
    if t == "date":
        return "DATE"
    if t == "timestamp":
        return "TIMESTAMP"
    if t == "float64":
        return "DOUBLE"
    if t == "float32":
        return "REAL"
    return "VARCHAR"


def quote_ident(name):
    return '"' + name.replace('"', '""') + '"'


CLAUDE_PAYLOAD = (
    '{"type": "result", "is_error": false, "structured_output": {"facts": ['
    '{"kind": "entity", "entity_type": "decision", "entity_name": "ship Friday", '
    '"quote": "ship Friday", "confidence": 0.9}, '
    '{"kind": "entity", "entity_type": "risk", "entity_name": "x", '
    '"quote": "absent", "confidence": 0.9}, '
    '{"kind": "entity", "entity_type": "risk", "entity_name": "y", '
    '"quote": "Friday", "confidence": 0.1}]}}'
)


def write_fake_claude(tmp_path):
    path = tmp_path / "fake_claude.py"
    src = (
        "#!" + sys.executable + "\n"
        "import sys\n"
        "try:\n"
        "    if not sys.stdin.isatty():\n"
        "        sys.stdin.read()\n"
        "except Exception:\n"
        "    pass\n"
        "sys.stdout.write(" + repr(CLAUDE_PAYLOAD) + " + '\\n')\n"
        "sys.stdout.flush()\n"
        "sys.exit(0)\n"
    )
    path.write_text(src, encoding="utf-8")
    make_executable(path)
    return path


def write_fake_dmt(tmp_path):
    path = tmp_path / "fake_dmt.py"
    log_path = tmp_path / "dmt.log"
    template = tmp_path / "template.duckdb"
    src = (
        "#!" + sys.executable + "\n"
        "import os\n"
        "import shutil\n"
        "import sys\n"
        "arg = sys.argv[1] if len(sys.argv) > 1 else ''\n"
        "with open(" + repr(str(log_path)) + ", 'a', encoding='utf-8') as fh:\n"
        "    fh.write(arg + '\\n')\n"
        "if arg == 'apply':\n"
        "    template = " + repr(str(template)) + "\n"
        "    if os.path.exists(template):\n"
        "        target = None\n"
        "        with open('profiles.yml', encoding='utf-8') as fh:\n"
        "            for line in fh:\n"
        "                s = line.strip()\n"
        "                if s.startswith('path:'):\n"
        "                    v = s[len('path:'):].strip()\n"
        "                    if len(v) >= 2 and v[0] == \"'\" and v[-1] == \"'\":\n"
        "                        v = v[1:-1].replace(\"''\", \"'\")\n"
        "                    elif len(v) >= 2 and v[0] == '\"' and v[-1] == '\"':\n"
        "                        v = v[1:-1]\n"
        "                    target = v\n"
        "                    break\n"
        "        if target:\n"
        "            shutil.copyfile(template, target)\n"
        "if arg == 'test':\n"
        "    print('Tests: 1 passed, 0 failed, 0 errored')\n"
        "sys.exit(0)\n"
    )
    path.write_text(src, encoding="utf-8")
    make_executable(path)
    return path


def test_ac_build_007_conversation_counts_and_two_ledger_runs(tmp_path, monkeypatch, capsys):
    root = tool_root()
    monkeypatch.chdir(str(root))

    w = tmp_path / "w"
    (w / "sources").mkdir(parents=True)
    (w / "sources" / "standup.vtt").write_bytes(
        "WEBVTT\n\n00:00:01.000 --> 00:00:02.000\n<v Ada>We ship Friday.\n".encode("utf-8")
    )
    duckdb_path = tmp_path / "out.duckdb"
    toml = (
        "[model]\n"
        "provider = \"anthropic\"\n"
        "\n"
        "[output]\n"
        "duckdb_path = " + json.dumps(str(duckdb_path)) + "\n"
    )
    (w / "factpull.toml").write_text(toml, encoding="utf-8")

    claude = write_fake_claude(tmp_path)
    dmt = write_fake_dmt(tmp_path)
    monkeypatch.setenv("FACTPULL_CLAUDE", str(claude))
    monkeypatch.setenv("FACTPULL_DMT", str(dmt))
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)

    # Build the conversation model the same way the build will, to create the tables.
    source_discovery = load_dependency("source-discovery")
    conversation_pipeline = load_dependency("conversation-pipeline")
    sources = source_discovery.discover(
        [str(w / "sources")], [], str(w), repo_root=str(root)
    )
    conv_sources = [s for s in sources if conversation_pipeline.is_conversation_source(s)]
    assert len(conv_sources) == 1

    fresh_ledger = tmp_path / "fresh_ledger"
    fresh_ledger.mkdir()
    conv = conversation_pipeline.build_conversations(
        conv_sources,
        model="m",
        passes=2,
        ledger_dir=str(fresh_ledger),
        now="2026-01-01T00:00:00Z",
        repo_root=str(root),
    )
    conv_model = field(conv, "model")

    template = tmp_path / "template.duckdb"
    con = duckdb.connect(str(template))
    try:
        for entity in field(conv_model, "entity_types"):
            cols = []
            for f in field(entity, "fields"):
                cols.append(quote_ident(field(f, "name")) + " " + duck_type(field(f, "type")))
            con.execute(
                "CREATE TABLE main." + quote_ident(field(entity, "name"))
                + " (" + ", ".join(cols) + ")"
            )
    finally:
        con.close()

    capsys.readouterr()
    build_task.main(["build", "--workspace", str(w)], repo_root=str(root))
    captured = capsys.readouterr()
    lines = captured.out.splitlines()

    expected_read = (
        "Read 1 conversation(s) with 1 message(s) from 1 source(s); "
        "1 fact(s) kept, 2 rejected (low_confidence 1, span_not_found 1)"
    )
    expected_disc = "Discrepancies: 0 open, 0 accepted, 0 resolved"
    assert expected_read in lines, "stdout:\n" + captured.out + "\nstderr:\n" + captured.err
    assert expected_disc in lines, "stdout:\n" + captured.out + "\nstderr:\n" + captured.err

    runs_path = w / ".factpull" / "ledger" / "runs.jsonl"
    assert runs_path.is_file(), "stderr:\n" + captured.err
    runs = [
        json.loads(line)
        for line in runs_path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    assert len(runs) == 2
    assert sorted(int(r["pass_no"]) for r in runs) == [1, 2]