# hotdocs-criterion: sha256:5973d67ffcd460725dd172b1bdcc5253a574d8cbe85f7d69701eb2416f716aa3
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


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


VTT_TEXT = "WEBVTT\n\n00:00:01.000 --> 00:00:02.000\n<v Ada>We ship Friday. Risk: the yellow case.\n"

FACT_SHIP = {"kind": "entity", "entity_type": "decision", "entity_name": "ship Friday",
             "quote": "ship Friday", "confidence": 0.9}
FACT_RISK = {"kind": "entity", "entity_type": "risk", "entity_name": "yellow case",
             "quote": "the yellow case", "confidence": 0.9}


def result_json(structured):
    return json.dumps({"type": "result", "is_error": False, "structured_output": structured})


def make_executable(path):
    path.chmod(path.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)


def write_fake_claude(path, count_path, first_out, later_out):
    src = (
        "#!" + sys.executable + "\n"
        "import os\n"
        "import sys\n"
        "COUNT = " + repr(str(count_path)) + "\n"
        "PAIRS = " + repr(result_json({"pairs": []})) + "\n"
        "GROUPS = " + repr(result_json({"groups": []})) + "\n"
        "LINKS = " + repr(result_json({"links": []})) + "\n"
        "FIRST = " + repr(first_out) + "\n"
        "LATER = " + repr(later_out) + "\n"
        "argv = sys.argv[1:]\n"
        "schema = None\n"
        "for i, a in enumerate(argv):\n"
        "    if a == '--json-schema' and i + 1 < len(argv):\n"
        "        schema = argv[i + 1]\n"
        "    elif a.startswith('--json-schema='):\n"
        "        schema = a[len('--json-schema='):]\n"
        "if schema is None:\n"
        "    schema = ' '.join(argv)\n"
        "if 'pairs' in schema:\n"
        "    out = PAIRS\n"
        "elif 'groups' in schema:\n"
        "    out = GROUPS\n"
        "elif 'links' in schema:\n"
        "    out = LINKS\n"
        "else:\n"
        "    n = 0\n"
        "    if os.path.exists(COUNT):\n"
        "        with open(COUNT, encoding='utf-8') as f:\n"
        "            t = f.read().strip()\n"
        "        n = int(t) if t else 0\n"
        "    n += 1\n"
        "    with open(COUNT, 'w', encoding='utf-8') as f:\n"
        "        f.write(str(n))\n"
        "    out = FIRST if n == 1 else LATER\n"
        "sys.stdout.write(out + '\\n')\n"
        "sys.stdout.flush()\n"
        "sys.exit(0)\n"
    )
    path.write_text(src, encoding="utf-8")
    make_executable(path)


def write_fake_dmt(path, log_path, template_path):
    src = (
        "#!" + sys.executable + "\n"
        "import os\n"
        "import re\n"
        "import shutil\n"
        "import sys\n"
        "LOG = " + repr(str(log_path)) + "\n"
        "TEMPLATE = " + repr(str(template_path)) + "\n"
        "args = sys.argv[1:]\n"
        "first = args[0] if args else ''\n"
        "with open(LOG, 'a', encoding='utf-8') as f:\n"
        "    f.write(first + '\\n')\n"
        "if first == 'apply' and os.path.exists(TEMPLATE):\n"
        "    with open('profiles.yml', encoding='utf-8') as f:\n"
        "        text = f.read()\n"
        "    m = re.search(r'^\\s*path:\\s*(.+?)\\s*$', text, re.M)\n"
        "    p = m.group(1)\n"
        "    if p[:1] in ('\"', \"'\") and p[-1:] == p[:1]:\n"
        "        p = p[1:-1]\n"
        "    shutil.copyfile(TEMPLATE, p)\n"
        "if first == 'test':\n"
        "    print('Tests: 1 passed, 0 failed, 0 errored')\n"
        "sys.exit(0)\n"
    )
    path.write_text(src, encoding="utf-8")
    make_executable(path)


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
    fallback = {"integer": "INTEGER", "smallint": "SMALLINT", "boolean": "BOOLEAN",
                "date": "DATE", "timestamp": "TIMESTAMP", "float64": "DOUBLE",
                "float32": "REAL", "json": "VARCHAR"}
    return fallback.get(t, "VARCHAR")


def quote_ident(name):
    return '"' + name.replace('"', '""') + '"'


def test_ac_build_008(tmp_path, monkeypatch, capsys):
    gen = next(p for p in Path(build_task.__file__).resolve().parents if p.name == "gen")
    tool_root = gen.parent

    # Workspace with one conversation source.
    w = tmp_path / "w"
    (w / "sources").mkdir(parents=True)
    vtt = w / "sources" / "standup.vtt"
    vtt.write_bytes(VTT_TEXT.encode("utf-8"))
    (w / "factpull.toml").write_text(
        "[model]\n"
        "provider = \"anthropic\"\n"
        "\n"
        "[output]\n"
        "duckdb_path = " + json.dumps(str(tmp_path / "factpull.duckdb")) + "\n",
        encoding="utf-8",
    )

    first_out = result_json({"facts": [FACT_SHIP, FACT_RISK]})
    later_out = result_json({"facts": [FACT_SHIP]})

    # Template model: built with a stand-in that always answers with the first call's facts.
    template_claude = tmp_path / "template_claude"
    write_fake_claude(template_claude, tmp_path / "template_count.txt", first_out, first_out)
    monkeypatch.setenv("FACTPULL_CLAUDE", str(template_claude))

    cp_path = gen / "conversation-pipeline" / "conversation_pipeline.py"
    conversation_pipeline = load_module(str(cp_path), "conversation_pipeline")
    source = types.SimpleNamespace(
        source_id="sources/standup.vtt",
        kind="text",
        path=str(vtt),
        content_hash=hashlib.sha256(vtt.read_bytes()).hexdigest(),
        media_type="text/vtt",
        meta={},
    )
    template_ledger = tmp_path / "template_ledger"
    template_ledger.mkdir()
    conv = conversation_pipeline.build_conversations(
        [source],
        model="m",
        passes=2,
        ledger_dir=str(template_ledger),
        now="2026-01-01T00:00:00Z",
        repo_root=str(tool_root),
    )
    conv_model = field(conv, "model")

    template = tmp_path / "template.duckdb"
    con = duckdb.connect(str(template))
    try:
        for et in field(conv_model, "entity_types"):
            cols = []
            for fl in field(et, "fields"):
                cols.append(quote_ident(field(fl, "name")) + " " + duck_type(field(fl, "type")))
            con.execute("CREATE TABLE main." + quote_ident(field(et, "name")) + " (" + ", ".join(cols) + ")")
    finally:
        con.close()

    # The build's stand-in: first extraction call both facts, later ones only the first.
    claude = tmp_path / "fake_claude"
    write_fake_claude(claude, tmp_path / "extract_count.txt", first_out, later_out)
    monkeypatch.setenv("FACTPULL_CLAUDE", str(claude))

    dmt = tmp_path / "fake_dmt"
    dmt_log = tmp_path / "dmt.log"
    write_fake_dmt(dmt, dmt_log, template)
    monkeypatch.setenv("FACTPULL_DMT", str(dmt))

    capsys.readouterr()
    rc = build_task.main(["build", "--workspace", str(w)])
    out, err = capsys.readouterr()

    assert rc == 0, "stdout:\n" + out + "\nstderr:\n" + err
    assert "Discrepancies: 1 open (unstable 1), 0 accepted, 0 resolved" in out.splitlines(), out

    con = duckdb.connect(str(tmp_path / "factpull.duckdb"), read_only=True)
    try:
        rows = con.execute("SELECT entity_name FROM main.open_discrepancy").fetchall()
    finally:
        con.close()
    assert len(rows) == 1, rows
    assert rows[0][0] == "yellow case"