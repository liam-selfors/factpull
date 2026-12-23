# hotdocs-criterion: sha256:35c816604d697593e9775b1eba998774fc545f25d234183f7cabcc7bf8b66fe2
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


VTT_TEXT = "WEBVTT\n\n00:00:01.000 --> 00:00:02.000\n<v Ada>We ship Friday. Risk: the yellow case.\n"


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


def _load_dependency(slug):
    gen = _gen_dir()
    module_name = slug.replace("-", "_")
    base = gen / slug
    path = base / (module_name + ".py")
    if not path.is_file():
        path = base / module_name / "__init__.py"
    return load_module(str(path), module_name)


def _make_executable(path):
    mode = os.stat(path).st_mode
    os.chmod(path, mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)


FACT_DECISION = {"kind": "entity", "entity_type": "decision", "entity_name": "ship Friday",
                 "quote": "ship Friday", "confidence": 0.9}
FACT_RISK = {"kind": "entity", "entity_type": "risk", "entity_name": "yellow case",
             "quote": "the yellow case", "confidence": 0.9}


def _result_json(structured):
    return json.dumps({"type": "result", "is_error": False, "structured_output": structured})


def _write_claude(path, counter_path, always_first):
    pairs_out = _result_json({"pairs": []})
    groups_out = _result_json({"groups": []})
    links_out = _result_json({"links": []})
    first_out = _result_json({"facts": [FACT_DECISION, FACT_RISK]})
    later_out = _result_json({"facts": [FACT_DECISION]})
    src = (
        "#!" + sys.executable + "\n"
        "import sys\n"
        "args = sys.argv[1:]\n"
        "schema = ''\n"
        "for i, a in enumerate(args):\n"
        "    if a == '--json-schema' and i + 1 < len(args):\n"
        "        schema = args[i + 1]\n"
        "    elif a.startswith('--json-schema='):\n"
        "        schema = a.split('=', 1)[1]\n"
        "if 'pairs' in schema:\n"
        "    sys.stdout.write(" + repr(pairs_out) + " + '\\n')\n"
        "elif 'groups' in schema:\n"
        "    sys.stdout.write(" + repr(groups_out) + " + '\\n')\n"
        "elif 'links' in schema:\n"
        "    sys.stdout.write(" + repr(links_out) + " + '\\n')\n"
        "else:\n"
        "    counter = " + repr(str(counter_path)) + "\n"
        "    try:\n"
        "        with open(counter, 'r') as f:\n"
        "            n = int(f.read().strip() or '0')\n"
        "    except OSError:\n"
        "        n = 0\n"
        "    n += 1\n"
        "    with open(counter, 'w') as f:\n"
        "        f.write(str(n))\n"
        "    if n == 1 or " + repr(bool(always_first)) + ":\n"
        "        sys.stdout.write(" + repr(first_out) + " + '\\n')\n"
        "    else:\n"
        "        sys.stdout.write(" + repr(later_out) + " + '\\n')\n"
        "sys.stdout.flush()\n"
        "sys.exit(0)\n"
    )
    Path(path).write_text(src, encoding="utf-8")
    _make_executable(path)


def _write_fake_dmt(path, log_path, template_path):
    src = (
        "#!" + sys.executable + "\n"
        "import json, os, shutil, sys\n"
        "args = sys.argv[1:]\n"
        "first = args[0] if args else ''\n"
        "with open(" + repr(str(log_path)) + ", 'a') as f:\n"
        "    f.write(first + '\\n')\n"
        "if first == 'apply':\n"
        "    template = " + repr(str(template_path)) + "\n"
        "    if os.path.exists(template):\n"
        "        target = None\n"
        "        with open('profiles.yml', 'r', encoding='utf-8') as f:\n"
        "            for line in f:\n"
        "                s = line.strip()\n"
        "                if s.startswith('path:'):\n"
        "                    v = s[len('path:'):].strip()\n"
        "                    if v.startswith(\"'\") and v.endswith(\"'\") and len(v) >= 2:\n"
        "                        v = v[1:-1].replace(\"''\", \"'\")\n"
        "                    elif v.startswith('\"') and v.endswith('\"') and len(v) >= 2:\n"
        "                        v = json.loads(v)\n"
        "                    target = v\n"
        "                    break\n"
        "        if target:\n"
        "            shutil.copyfile(template, target)\n"
        "if first == 'test':\n"
        "    sys.stdout.write('Tests: 1 passed, 0 failed, 0 errored\\n')\n"
        "sys.exit(0)\n"
    )
    Path(path).write_text(src, encoding="utf-8")
    _make_executable(path)


def _duckdb_type(logical):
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


def test_ac_build_008_unstable_discrepancy_open(tmp_path, monkeypatch, capsys):
    w = tmp_path / "w"
    sources_dir = w / "sources"
    sources_dir.mkdir(parents=True)
    vtt_path = sources_dir / "standup.vtt"
    vtt_bytes = VTT_TEXT.encode("utf-8")
    vtt_path.write_bytes(vtt_bytes)

    duckdb_path = tmp_path / "factpull.duckdb"
    toml_text = (
        "[model]\n"
        "provider = \"anthropic\"\n"
        "\n"
        "[output]\n"
        "duckdb_path = " + json.dumps(str(duckdb_path)) + "\n"
    )
    (w / "factpull.toml").write_text(toml_text, encoding="utf-8")

    # Fake dmt.
    dmt_log = tmp_path / "dmt.log"
    template_path = tmp_path / "template.duckdb"
    dmt_script = tmp_path / "fake_dmt"
    _write_fake_dmt(dmt_script, dmt_log, template_path)
    monkeypatch.setenv("FACTPULL_DMT", str(dmt_script))

    # Template: build the conversation model with the first call's facts.
    template_claude = tmp_path / "template_claude"
    _write_claude(template_claude, tmp_path / "template_counter.txt", always_first=True)
    monkeypatch.setenv("FACTPULL_CLAUDE", str(template_claude))

    gen = _gen_dir()
    conversation_pipeline = _load_dependency("conversation-pipeline")
    source = types.SimpleNamespace(
        source_id="sources/standup.vtt",
        kind="text",
        path=str(vtt_path.resolve()),
        content_hash=hashlib.sha256(vtt_bytes).hexdigest(),
        media_type="text/vtt",
        meta={},
    )
    template_ledger = tmp_path / "template_ledger"
    template_ledger.mkdir()
    template_cache = tmp_path / "template_cache"
    template_cache.mkdir()
    conv = conversation_pipeline.build_conversations(
        [source],
        model="m",
        cache_dir=str(template_cache),
        passes=2,
        ledger_dir=str(template_ledger),
        now="2026-01-01T00:00:00Z",
        repo_root=str(gen.parent),
    )
    conv_model = field(conv, "model")
    entity_types = field(conv_model, "entity_types")
    assert entity_types

    con = duckdb.connect(str(template_path))
    try:
        for et in entity_types:
            cols = []
            for fl in field(et, "fields"):
                cols.append(_quote_ident(field(fl, "name")) + " " + _duckdb_type(field(fl, "type")))
            con.execute("CREATE TABLE main." + _quote_ident(field(et, "name")) + " (" + ", ".join(cols) + ")")
    finally:
        con.close()

    # The build's own model script.
    build_claude = tmp_path / "build_claude"
    _write_claude(build_claude, tmp_path / "build_counter.txt", always_first=False)
    monkeypatch.setenv("FACTPULL_CLAUDE", str(build_claude))

    capsys.readouterr()
    rc = build_task.main(["build", "--workspace", str(w)])
    captured = capsys.readouterr()

    assert rc == 0, "stdout:\n" + captured.out + "\nstderr:\n" + captured.err
    lines = captured.out.splitlines()
    assert "Discrepancies: 1 open (unstable 1), 0 accepted, 0 resolved" in lines, captured.out

    con = duckdb.connect(str(duckdb_path), read_only=True)
    try:
        cur = con.execute("SELECT * FROM main.open_discrepancy")
        rows = cur.fetchall()
        names = [d[0] for d in cur.description]
    finally:
        con.close()
    assert len(rows) == 1, rows
    idx = names.index("entity_name")
    assert rows[0][idx] == "yellow case"