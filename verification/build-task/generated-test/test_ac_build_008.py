# hotdocs-criterion: sha256:2ee26029395ad34a7f38fc8f788e1985235d559c98454267a2d846ae51864d93
import hashlib
import importlib.util
import json
import os
import re
import sys
import types
from pathlib import Path

import duckdb

import build_task


VTT = "WEBVTT\n\n00:00:01.000 --> 00:00:02.000\n<v Ada>We ship Friday. Risk: the yellow case.\n"

FIRST_FACTS = [
    {"kind": "entity", "entity_type": "decision", "entity_name": "ship Friday",
     "quote": "ship Friday", "confidence": 0.9},
    {"kind": "entity", "entity_type": "risk", "entity_name": "yellow case",
     "quote": "the yellow case", "confidence": 0.9},
]


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def gen_dir():
    return next(p for p in Path(build_task.__file__).resolve().parents if p.name == "gen")


def load_dependency(slug):
    gen = gen_dir()
    module_name = slug.replace("-", "_")
    base = gen / slug
    path = base / (module_name + ".py")
    if not path.is_file():
        path = base / module_name / "__init__.py"
    existing = sys.modules.get(module_name)
    if existing is not None and getattr(existing, "__file__", None):
        try:
            if Path(existing.__file__).resolve() == path.resolve():
                return existing
        except OSError:
            pass
    return load_module(str(path), module_name)


def duck_type(logical):
    t = logical.strip().lower()
    if t.startswith("string"):
        return "VARCHAR"
    if t == "bigint":
        return "BIGINT"
    m = re.fullmatch(r"decimal\(\s*(\d+)\s*,\s*(\d+)\s*\)", t)
    if m:
        return "DECIMAL(" + m.group(1) + "," + m.group(2) + ")"
    if t == "timestamp_tz":
        return "TIMESTAMPTZ"
    if t == "timestamp":
        return "TIMESTAMP"
    if t == "integer":
        return "INTEGER"
    if t == "smallint":
        return "SMALLINT"
    if t == "boolean":
        return "BOOLEAN"
    if t == "date":
        return "DATE"
    return "VARCHAR"


def quote_ident(name):
    return '"' + name.replace('"', '""') + '"'


def schema_text(args, kwargs):
    candidates = list(args) + list(kwargs.values())
    for value in candidates:
        if isinstance(value, dict):
            return json.dumps(value, sort_keys=True)
    return ""


def fake_call(*args, **kwargs):
    text = schema_text(args, kwargs)
    if "pairs" in text:
        return {"pairs": []}
    if "groups" in text:
        return {"groups": []}
    if "links" in text:
        return {"links": []}
    return {"facts": [dict(f) for f in FIRST_FACTS]}


def write_executable(path, lines):
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    os.chmod(str(path), 0o755)


def test_ac_build_008(tmp_path, monkeypatch, capsys):
    # Workspace
    w = tmp_path / "ws"
    (w / "sources").mkdir(parents=True)
    vtt_path = w / "sources" / "standup.vtt"
    vtt_bytes = VTT.encode("utf-8")
    vtt_path.write_bytes(vtt_bytes)
    duckdb_path = tmp_path / "out.duckdb"
    toml = (
        "[sources]\n"
        "paths = [\"sources\"]\n"
        "\n"
        "[model]\n"
        "provider = \"anthropic\"\n"
        "\n"
        "[output]\n"
        "duckdb_path = " + json.dumps(str(duckdb_path)) + "\n"
    )
    (w / "factpull.toml").write_text(toml, encoding="utf-8")

    # Fake claude
    count_path = tmp_path / "extract_count.txt"
    claude_log = tmp_path / "claude_log.txt"
    first_json = json.dumps({"facts": FIRST_FACTS})
    only_json = json.dumps({"facts": FIRST_FACTS[:1]})
    claude = tmp_path / "fake_claude"
    write_executable(claude, [
        "#!" + sys.executable,
        "import json, sys",
        "COUNT = " + repr(str(count_path)),
        "LOG = " + repr(str(claude_log)),
        "FIRST = " + repr(first_json),
        "ONLY = " + repr(only_json),
        "args = sys.argv[1:]",
        "schema = ''",
        "for i, a in enumerate(args):",
        "    if a == '--json-schema' and i + 1 < len(args):",
        "        schema = args[i + 1]",
        "    elif a.startswith('--json-schema='):",
        "        schema = a[len('--json-schema='):]",
        "def out(payload):",
        "    print(json.dumps({'type': 'result', 'is_error': False, 'structured_output': payload}))",
        "with open(LOG, 'a') as fh:",
        "    fh.write('call\\n')",
        "if 'pairs' in schema:",
        "    out({'pairs': []})",
        "elif 'groups' in schema:",
        "    out({'groups': []})",
        "elif 'links' in schema:",
        "    out({'links': []})",
        "else:",
        "    try:",
        "        with open(COUNT) as fh:",
        "            n = int(fh.read().strip() or '0')",
        "    except FileNotFoundError:",
        "        n = 0",
        "    n += 1",
        "    with open(COUNT, 'w') as fh:",
        "        fh.write(str(n))",
        "    if n == 1:",
        "        out(json.loads(FIRST))",
        "    else:",
        "        out(json.loads(ONLY))",
        "sys.exit(0)",
    ])

    # Fake dmt
    dmt_log = tmp_path / "dmt_log.txt"
    template = tmp_path / "template.duckdb"
    dmt = tmp_path / "fake_dmt"
    write_executable(dmt, [
        "#!" + sys.executable,
        "import os, re, shutil, sys",
        "LOG = " + repr(str(dmt_log)),
        "TEMPLATE = " + repr(str(template)),
        "PATTERN = " + repr(r"^\s*path:\s*(.*?)\s*$"),
        "cmd = sys.argv[1] if len(sys.argv) > 1 else ''",
        "with open(LOG, 'a') as fh:",
        "    fh.write(cmd + '\\n')",
        "if cmd == 'apply' and os.path.exists(TEMPLATE):",
        "    target = None",
        "    with open('profiles.yml', encoding='utf-8') as fh:",
        "        for line in fh:",
        "            m = re.match(PATTERN, line.rstrip('\\n'))",
        "            if m:",
        "                target = m.group(1)",
        "                break",
        "    if target is not None:",
        "        if len(target) >= 2 and target[0] == target[-1] == \"'\":",
        "            target = target[1:-1].replace(\"''\", \"'\")",
        "        elif len(target) >= 2 and target[0] == target[-1] == '\"':",
        "            target = target[1:-1]",
        "        shutil.copyfile(TEMPLATE, target)",
        "if cmd == 'test':",
        "    print('Tests: 1 passed, 0 failed, 0 errored')",
        "sys.exit(0)",
    ])

    monkeypatch.setenv("FACTPULL_CLAUDE", str(claude))
    monkeypatch.setenv("FACTPULL_DMT", str(dmt))

    # Build the conversation model the way the criterion says, to create the tables
    repo_root = str(gen_dir().parent)
    pipeline = load_dependency("conversation-pipeline")
    source = types.SimpleNamespace(
        source_id="sources/standup.vtt",
        kind="text",
        path=str(vtt_path),
        content_hash=hashlib.sha256(vtt_bytes).hexdigest(),
        media_type="text/vtt",
        meta={},
    )
    ledger_tmp = tmp_path / "model_ledger"
    ledger_tmp.mkdir()
    conv = pipeline.build_conversations(
        [source],
        model="m",
        cache_dir=None,
        passes=2,
        ledger_dir=str(ledger_tmp),
        now="2026-01-01T00:00:00Z",
        call=fake_call,
        repo_root=repo_root,
    )
    conv_model = field(conv, "model")
    entity_types = list(field(conv_model, "entity_types"))
    assert entity_types

    con = duckdb.connect(str(template))
    try:
        for et in entity_types:
            cols = []
            for f in field(et, "fields"):
                cols.append(quote_ident(field(f, "name")) + " " + duck_type(field(f, "type")))
            con.execute(
                "CREATE TABLE main." + quote_ident(field(et, "name")) + " (" + ", ".join(cols) + ")"
            )
    finally:
        con.close()

    # Exercise
    capsys.readouterr()
    rc = build_task.main(["build", "--workspace", str(w)])
    captured = capsys.readouterr()

    assert rc == 0, "stdout:\n" + captured.out + "\nstderr:\n" + captured.err
    assert "Discrepancies: 1 open (unstable 1), 0 accepted, 0 resolved" in captured.out.splitlines(), (
        "stdout:\n" + captured.out + "\nstderr:\n" + captured.err
    )

    con = duckdb.connect(str(duckdb_path), read_only=True)
    try:
        rows = con.execute("SELECT entity_name FROM main.open_discrepancy").fetchall()
    finally:
        con.close()
    assert len(rows) == 1
    assert rows[0][0] == "yellow case"