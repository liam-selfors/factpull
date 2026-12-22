# hotdocs-criterion: sha256:08874ecc1be664c30b6b62ecae2205be1539c3c73fdd28cdb0113994c613b2b6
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


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _gen_dir():
    return next(p for p in Path(build_task.__file__).resolve().parents if p.name == "gen")


def _load_dep(slug):
    gen = _gen_dir()
    module_name = slug.replace("-", "_")
    base = gen / slug
    path = base / (module_name + ".py")
    if not path.is_file():
        path = base / module_name / "__init__.py"
    existing = sys.modules.get(module_name)
    if existing is not None and getattr(existing, "__file__", None):
        if Path(existing.__file__).resolve() == path.resolve():
            return existing
    return load_module(str(path), module_name)


def _make_executable(path):
    os.chmod(path, os.stat(path).st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)


def _duckdb_type(logical):
    t = logical.strip().lower()
    if t.startswith("string"):
        return "VARCHAR"
    if t == "bigint":
        return "BIGINT"
    if t.startswith("decimal"):
        return "DECIMAL" + logical.strip()[len("decimal"):]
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
        return "FLOAT"
    if t == "json":
        return "JSON"
    return "VARCHAR"


def _quote_ident(name):
    return '"' + name.replace('"', '""') + '"'


def test_ac_build_008(tmp_path, monkeypatch, capsys):
    repo_root = str(_gen_dir().parent)

    # Workspace
    w = tmp_path / "ws"
    (w / "sources").mkdir(parents=True)
    vtt_text = "WEBVTT\n\n00:00:01.000 --> 00:00:02.000\n<v Ada>We ship Friday. Risk: the yellow case.\n"
    vtt_path = w / "sources" / "standup.vtt"
    vtt_path.write_bytes(vtt_text.encode("utf-8"))
    duckdb_path = tmp_path / "out" / "factpull.duckdb"
    duckdb_path.parent.mkdir(parents=True)
    toml = (
        "[sources]\n"
        "paths = [\"sources\"]\n"
        "\n"
        "[model]\n"
        "provider = \"anthropic\"\n"
        "\n"
        "[extract]\n"
        "passes = 2\n"
        "\n"
        "[output]\n"
        "duckdb_path = " + json.dumps(str(duckdb_path)) + "\n"
    )
    (w / "factpull.toml").write_text(toml, encoding="utf-8")

    # Fake claude
    counter_path = tmp_path / "extract_count.txt"
    both_facts = (
        '{"type": "result", "is_error": false, '
        '"structured_output": {"facts": [{"kind": "entity", "entity_type": "decision", '
        '"entity_name": "ship Friday", "quote": "ship Friday", "confidence": 0.9}, '
        '{"kind": "entity", "entity_type": "risk", "entity_name": "yellow case", '
        '"quote": "the yellow case", "confidence": 0.9}]}}'
    )
    first_fact = (
        '{"type": "result", "is_error": false, '
        '"structured_output": {"facts": [{"kind": "entity", "entity_type": "decision", '
        '"entity_name": "ship Friday", "quote": "ship Friday", "confidence": 0.9}]}}'
    )
    pairs_out = '{"type": "result", "is_error": false, "structured_output": {"pairs": []}}'
    groups_out = '{"type": "result", "is_error": false, "structured_output": {"groups": []}}'
    links_out = '{"type": "result", "is_error": false, "structured_output": {"links": []}}'
    claude_src = (
        "#!" + sys.executable + "\n"
        "import sys, os\n"
        "COUNTER = " + repr(str(counter_path)) + "\n"
        "BOTH = " + repr(both_facts) + "\n"
        "FIRST = " + repr(first_fact) + "\n"
        "PAIRS = " + repr(pairs_out) + "\n"
        "GROUPS = " + repr(groups_out) + "\n"
        "LINKS = " + repr(links_out) + "\n"
        "args = sys.argv[1:]\n"
        "schema = None\n"
        "for i, a in enumerate(args):\n"
        "    if a == '--json-schema' and i + 1 < len(args):\n"
        "        schema = args[i + 1]\n"
        "        break\n"
        "    if a.startswith('--json-schema='):\n"
        "        schema = a[len('--json-schema='):]\n"
        "        break\n"
        "if schema is None:\n"
        "    schema = ' '.join(args)\n"
        "if 'pairs' in schema:\n"
        "    sys.stdout.write(PAIRS + '\\n')\n"
        "elif 'groups' in schema:\n"
        "    sys.stdout.write(GROUPS + '\\n')\n"
        "elif 'links' in schema:\n"
        "    sys.stdout.write(LINKS + '\\n')\n"
        "else:\n"
        "    n = 0\n"
        "    if os.path.exists(COUNTER):\n"
        "        with open(COUNTER, encoding='utf-8') as f:\n"
        "            text = f.read().strip()\n"
        "        n = int(text) if text else 0\n"
        "    n += 1\n"
        "    with open(COUNTER, 'w', encoding='utf-8') as f:\n"
        "        f.write(str(n))\n"
        "    sys.stdout.write((BOTH if n == 1 else FIRST) + '\\n')\n"
        "sys.stdout.flush()\n"
        "sys.exit(0)\n"
    )
    claude_path = tmp_path / "fake_claude"
    claude_path.write_text(claude_src, encoding="utf-8")
    _make_executable(claude_path)

    # Fake dmt
    dmt_log = tmp_path / "dmt.log"
    template = tmp_path / "template.duckdb"
    dmt_src = (
        "#!" + sys.executable + "\n"
        "import sys, os, shutil\n"
        "LOG = " + repr(str(dmt_log)) + "\n"
        "TEMPLATE = " + repr(str(template)) + "\n"
        "args = sys.argv[1:]\n"
        "with open(LOG, 'a', encoding='utf-8') as f:\n"
        "    f.write((args[0] if args else '') + '\\n')\n"
        "if args and args[0] == 'apply' and os.path.exists(TEMPLATE):\n"
        "    target = None\n"
        "    with open('profiles.yml', encoding='utf-8') as f:\n"
        "        for line in f:\n"
        "            s = line.strip()\n"
        "            if s.startswith('path:'):\n"
        "                v = s[len('path:'):].strip()\n"
        "                if len(v) >= 2 and v[0] == v[-1] and v[0] in ('\"', \"'\"):\n"
        "                    v = v[1:-1]\n"
        "                target = v\n"
        "    if target:\n"
        "        shutil.copyfile(TEMPLATE, target)\n"
        "if args and args[0] == 'test':\n"
        "    print('Tests: 1 passed, 0 failed, 0 errored')\n"
        "sys.exit(0)\n"
    )
    dmt_path = tmp_path / "fake_dmt"
    dmt_path.write_text(dmt_src, encoding="utf-8")
    _make_executable(dmt_path)

    monkeypatch.setenv("FACTPULL_CLAUDE", str(claude_path))
    monkeypatch.setenv("FACTPULL_DMT", str(dmt_path))

    # Build the conversation model the way the build will, to create its tables.
    conversation_pipeline = _load_dep("conversation-pipeline")
    source = types.SimpleNamespace(
        source_id="sources/standup.vtt",
        kind="text",
        path=str(vtt_path),
        content_hash=hashlib.sha256(vtt_path.read_bytes()).hexdigest(),
        media_type="text/vtt",
        meta={},
    )
    test_ledger = tmp_path / "test_ledger"
    test_ledger.mkdir()
    test_cache = tmp_path / "test_cache"
    test_cache.mkdir()
    conv = conversation_pipeline.build_conversations(
        [source],
        model="m",
        cache_dir=str(test_cache),
        passes=2,
        ledger_dir=str(test_ledger),
        now="2026-01-01T00:00:00Z",
        reserved=[],
        tables=[],
        repo_root=repo_root,
    )
    # The build's own extraction calls start counting from the first again.
    if counter_path.exists():
        counter_path.unlink()

    model = field(conv, "model")
    entity_types = list(field(model, "entity_types"))
    ledger = field(conv, "ledger")
    if ledger is not None:
        ledger_model = field(ledger, "model")
        known = {field(e, "name") for e in entity_types}
        for e in field(ledger_model, "entity_types"):
            if field(e, "name") not in known:
                entity_types.append(e)
                known.add(field(e, "name"))

    con = duckdb.connect(str(template))
    try:
        for et in entity_types:
            cols = []
            for f in field(et, "fields"):
                cols.append(_quote_ident(field(f, "name")) + " " + _duckdb_type(field(f, "type")))
            con.execute(
                "CREATE TABLE IF NOT EXISTS main." + _quote_ident(field(et, "name"))
                + " (" + ", ".join(cols) + ")"
            )
    finally:
        con.close()

    rc = build_task.main(["build", "--workspace", str(w)], repo_root=repo_root)
    captured = capsys.readouterr()

    assert rc == 0, captured.out + "\n" + captured.err
    assert "Discrepancies: 1 open (unstable 1), 0 accepted, 0 resolved" in captured.out.splitlines(), (
        captured.out + "\n" + captured.err
    )

    con = duckdb.connect(str(duckdb_path), read_only=True)
    try:
        rows = con.execute("SELECT entity_name FROM main.open_discrepancy").fetchall()
    finally:
        con.close()
    assert rows == [("yellow case",)]