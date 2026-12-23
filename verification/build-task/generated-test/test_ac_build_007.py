# hotdocs-criterion: sha256:075ca7ff64292ec04735cbfef1e99b18c2a41c6eae41644615abea5c85ea9cc7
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

CLAUDE_OUTPUT = {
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


def _dep_path(slug):
    module_name = slug.replace("-", "_")
    roots = []
    cwd_base = Path.cwd() / "gen" / slug
    if cwd_base.is_dir():
        roots.append(cwd_base)
    gen = next(p for p in Path(build_task.__file__).resolve().parents if p.name == "gen")
    roots.append(gen / slug)
    for base in roots:
        flat = base / (module_name + ".py")
        if flat.is_file():
            return flat, module_name
        pkg = base / module_name / "__init__.py"
        if pkg.is_file():
            return pkg, module_name
    raise AssertionError("dependency not found: " + slug)


def _load_dep(slug):
    path, module_name = _dep_path(slug)
    existing = sys.modules.get(module_name)
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and Path(existing_file).resolve() == path.resolve():
            return existing
    return load_module(str(path), module_name)


def _repo_root_for_deps():
    if (Path.cwd() / "gen").is_dir():
        return str(Path.cwd())
    gen = next(p for p in Path(build_task.__file__).resolve().parents if p.name == "gen")
    return str(gen.parent)


def _duck_type(logical):
    t = str(logical).strip()
    low = t.lower()
    if low.startswith("string"):
        return "VARCHAR"
    if low == "bigint":
        return "BIGINT"
    if low.startswith("decimal"):
        return "DECIMAL" + t[len("decimal"):]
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
        return "FLOAT"
    return "VARCHAR"


def _quote_ident(name):
    return '"' + str(name).replace('"', '""') + '"'


def _make_executable(path, text):
    path.write_text(text, encoding="utf-8")
    path.chmod(path.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)


def _write_claude(path):
    text = (
        "#!" + sys.executable + "\n"
        + "import select\n"
        + "import sys\n"
        + "try:\n"
        + "    r, _, _ = select.select([sys.stdin], [], [], 2)\n"
        + "    if r:\n"
        + "        sys.stdin.read()\n"
        + "except Exception:\n"
        + "    pass\n"
        + "sys.stdout.write(" + repr(json.dumps(CLAUDE_OUTPUT) + "\n") + ")\n"
        + "sys.stdout.flush()\n"
        + "sys.exit(0)\n"
    )
    _make_executable(path, text)


DMT_BODY = (
    "cmd = sys.argv[1] if len(sys.argv) > 1 else ''\n"
    "with open(LOG, 'a', encoding='utf-8') as f:\n"
    "    f.write(cmd + NL)\n"
    "if cmd == 'apply' and os.path.exists(TEMPLATE):\n"
    "    target = None\n"
    "    if os.path.exists('profiles.yml'):\n"
    "        with open('profiles.yml', encoding='utf-8') as f:\n"
    "            for line in f:\n"
    "                s = line.strip()\n"
    "                if s.startswith('path:'):\n"
    "                    target = s[len('path:'):].strip()\n"
    "                    if len(target) >= 2 and target[0] == target[-1] and target[0] in QUOTES:\n"
    "                        target = target[1:-1]\n"
    "                    break\n"
    "    if target:\n"
    "        shutil.copyfile(TEMPLATE, target)\n"
    "if cmd == 'test':\n"
    "    sys.stdout.write(TESTS + NL)\n"
    "sys.exit(0)\n"
)


def _write_dmt(path, log, template):
    text = (
        "#!" + sys.executable + "\n"
        + "import os\n"
        + "import shutil\n"
        + "import sys\n"
        + "LOG = " + repr(str(log)) + "\n"
        + "TEMPLATE = " + repr(str(template)) + "\n"
        + "NL = " + repr("\n") + "\n"
        + "QUOTES = " + repr(("\"", "'")) + "\n"
        + "TESTS = " + repr("Tests: 1 passed, 0 failed, 0 errored") + "\n"
        + DMT_BODY
    )
    _make_executable(path, text)


def test_ac_build_007(tmp_path, monkeypatch, capsys):
    import duckdb

    workspace = tmp_path / "w"
    sources_dir = workspace / "sources"
    sources_dir.mkdir(parents=True)
    vtt = sources_dir / "standup.vtt"
    vtt.write_bytes(VTT_TEXT.encode("utf-8"))

    duckdb_path = workspace / "factpull.duckdb"
    toml = (
        "[model]\n"
        + "provider = \"anthropic\"\n"
        + "\n"
        + "[output]\n"
        + "duckdb_path = " + repr(str(duckdb_path)) + "\n"
    )
    (workspace / "factpull.toml").write_text(toml, encoding="utf-8")

    claude = tmp_path / "fake_claude.py"
    _write_claude(claude)
    monkeypatch.setenv("FACTPULL_CLAUDE", str(claude))
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)

    log = tmp_path / "dmt.log"
    template = tmp_path / "template.duckdb"
    dmt = tmp_path / "fake_dmt.py"
    _write_dmt(dmt, log, template)
    monkeypatch.setenv("FACTPULL_DMT", str(dmt))

    # Build the conversation model the way the criterion states, to create its tables.
    conversation_pipeline = _load_dep("conversation-pipeline")
    source = types.SimpleNamespace(
        source_id="sources/standup.vtt",
        kind="text",
        path=str(vtt),
        content_hash=hashlib.sha256(vtt.read_bytes()).hexdigest(),
        media_type="text/vtt",
        meta={},
    )
    test_ledger = tmp_path / "test-ledger"
    test_ledger.mkdir()
    conv = conversation_pipeline.build_conversations(
        [source],
        model="m",
        passes=2,
        ledger_dir=str(test_ledger),
        now="2026-01-01T00:00:00Z",
        repo_root=_repo_root_for_deps(),
    )
    model = field(conv, "model")
    entity_types = field(model, "entity_types")
    assert entity_types, "conversation model names no entity type"

    con = duckdb.connect(str(template))
    try:
        for et in entity_types:
            cols = []
            for f in field(et, "fields"):
                cols.append(_quote_ident(field(f, "name")) + " " + _duck_type(field(f, "type")))
            con.execute(
                "CREATE TABLE main." + _quote_ident(field(et, "name")) + " (" + ", ".join(cols) + ")"
            )
    finally:
        con.close()

    capsys.readouterr()
    rc = build_task.main(["build", "--workspace", str(workspace)])
    captured = capsys.readouterr()
    out_lines = captured.out.splitlines()

    expected_read = (
        "Read 1 conversation(s) with 1 message(s) from 1 source(s); "
        "1 fact(s) kept, 2 rejected (low_confidence 1, span_not_found 1)"
    )
    expected_disc = "Discrepancies: 0 open, 0 accepted, 0 resolved"
    detail = "rc=" + repr(rc) + "\nstdout:\n" + captured.out + "\nstderr:\n" + captured.err
    assert expected_read in out_lines, detail
    assert expected_disc in out_lines, detail

    runs_path = workspace / ".factpull" / "ledger" / "runs.jsonl"
    assert runs_path.is_file(), detail
    runs = [json.loads(line) for line in runs_path.read_text(encoding="utf-8").splitlines() if line.strip()]
    assert len(runs) == 2, runs
    assert sorted(field(r, "pass_no") for r in runs) == [1, 2], runs