# hotdocs-criterion: sha256:6aab0afb0e000b5185949064badb185652776cef818cd59bd240e9b8da681295
import hashlib
import importlib.util
import json
import os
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


VTT_TEXT = (
    "WEBVTT\n\n00:00:01.000 --> 00:00:02.000\n"
    "<v Ada>We ship Friday. Risk: the yellow case.\n"
)

FACTS = [
    {
        "kind": "entity",
        "entity_type": "decision",
        "entity_name": "ship Friday",
        "quote": "ship Friday",
        "confidence": 0.9,
    },
    {
        "kind": "entity",
        "entity_type": "risk",
        "entity_name": "yellow case",
        "quote": "the yellow case",
        "confidence": 0.9,
    },
]


def write_executable(path, lines):
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    os.chmod(str(path), 0o755)


def write_claude_script(path, count_path):
    # count_path None: always print both facts (used to build the template).
    lines = [
        "#!" + sys.executable,
        "import json",
        "import os",
        "import sys",
        "FACTS = " + repr(FACTS),
        "COUNT_PATH = " + repr(None if count_path is None else str(count_path)),
        "args = sys.argv[1:]",
        "schema = ''",
        "for i, a in enumerate(args):",
        "    if a == '--json-schema' and i + 1 < len(args):",
        "        schema = args[i + 1]",
        "    elif a.startswith('--json-schema='):",
        "        schema = a[len('--json-schema='):]",
        "def out(so):",
        "    sys.stdout.write(json.dumps({'type': 'result', 'is_error': False, 'structured_output': so}))",
        "    sys.stdout.flush()",
        "if 'pairs' in schema:",
        "    out({'pairs': []})",
        "elif 'groups' in schema:",
        "    out({'groups': []})",
        "elif 'links' in schema:",
        "    out({'links': []})",
        "else:",
        "    if COUNT_PATH is None:",
        "        out({'facts': FACTS})",
        "    else:",
        "        n = 0",
        "        if os.path.exists(COUNT_PATH):",
        "            with open(COUNT_PATH, encoding='utf-8') as f:",
        "                text = f.read().strip()",
        "            n = int(text) if text else 0",
        "        n += 1",
        "        with open(COUNT_PATH, 'w', encoding='utf-8') as f:",
        "            f.write(str(n))",
        "        out({'facts': FACTS if n == 1 else FACTS[:1]})",
        "sys.exit(0)",
    ]
    write_executable(path, lines)


def write_fake_dmt(path, log_path, template_path):
    lines = [
        "#!" + sys.executable,
        "import os",
        "import shutil",
        "import sys",
        "LOG = " + repr(str(log_path)),
        "TEMPLATE = " + repr(str(template_path)),
        "arg = sys.argv[1] if len(sys.argv) > 1 else ''",
        "with open(LOG, 'a', encoding='utf-8') as f:",
        "    f.write(arg + '\\n')",
        "if arg == 'apply' and os.path.exists(TEMPLATE):",
        "    target = None",
        "    with open('profiles.yml', encoding='utf-8') as f:",
        "        for line in f:",
        "            s = line.strip()",
        "            if s.startswith('path:'):",
        "                target = s[len('path:'):].strip()",
        "                if len(target) >= 2 and target[0] == target[-1] and target[0] in '\\'\"':",
        "                    target = target[1:-1]",
        "    if target:",
        "        shutil.copyfile(TEMPLATE, target)",
        "if arg == 'test':",
        "    print('Tests: 1 passed, 0 failed, 0 errored')",
        "sys.exit(0)",
    ]
    write_executable(path, lines)


def duckdb_type(logical):
    t = logical.strip().lower()
    if t.startswith("string"):
        return "VARCHAR"
    if t == "bigint":
        return "BIGINT"
    if t.startswith("decimal"):
        return t.upper()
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
    if t == "float64":
        return "DOUBLE"
    if t == "float32":
        return "REAL"
    return "VARCHAR"


def quote_ident(name):
    return '"' + name.replace('"', '""') + '"'


def test_ac_build_008(tmp_path, monkeypatch, capsys):
    gen = next(p for p in Path(build_task.__file__).resolve().parents if p.name == "gen")

    # Workspace
    w = tmp_path / "w"
    (w / "sources").mkdir(parents=True)
    vtt_path = w / "sources" / "standup.vtt"
    vtt_path.write_bytes(VTT_TEXT.encode("utf-8"))
    duckdb_path = tmp_path / "out.duckdb"
    toml = (
        "[sources]\n"
        + "paths = [" + json.dumps("sources") + "]\n\n"
        + "[model]\n"
        + "provider = " + json.dumps("anthropic") + "\n\n"
        + "[output]\n"
        + "duckdb_path = " + json.dumps(duckdb_path.as_posix()) + "\n"
    )
    (w / "factpull.toml").write_text(toml, encoding="utf-8")

    # Template DuckDB built from the conversation model
    template_claude = tmp_path / "claude_template.py"
    write_claude_script(template_claude, None)
    monkeypatch.setenv("FACTPULL_CLAUDE", str(template_claude))

    base = gen / "conversation-pipeline"
    cp_path = (
        base / "conversation_pipeline.py"
        if (base / "conversation_pipeline.py").is_file()
        else base / "conversation_pipeline" / "__init__.py"
    )
    conversation_pipeline = load_module(str(cp_path), "conversation_pipeline")

    source = types.SimpleNamespace(
        source_id="sources/standup.vtt",
        kind="text",
        path=str(vtt_path),
        content_hash=hashlib.sha256(vtt_path.read_bytes()).hexdigest(),
        media_type="text/vtt",
        meta={},
    )
    template_ledger = tmp_path / "template-ledger"
    template_ledger.mkdir()
    conv = conversation_pipeline.build_conversations(
        [source],
        model="m",
        cache_dir=None,
        passes=2,
        ledger_dir=str(template_ledger),
        now="2026-01-01T00:00:00Z",
    )
    model = field(conv, "model")

    template_path = tmp_path / "template.duckdb"
    con = duckdb.connect(str(template_path))
    try:
        for entity in field(model, "entity_types"):
            cols = []
            for f in field(entity, "fields"):
                cols.append(quote_ident(field(f, "name")) + " " + duckdb_type(field(f, "type")))
            con.execute(
                "CREATE TABLE main." + quote_ident(field(entity, "name")) + " (" + ", ".join(cols) + ")"
            )
    finally:
        con.close()

    # Fake dmt and counting Claude
    dmt_log = tmp_path / "dmt.log"
    fake_dmt = tmp_path / "fake_dmt.py"
    write_fake_dmt(fake_dmt, dmt_log, template_path)
    monkeypatch.setenv("FACTPULL_DMT", str(fake_dmt))

    count_path = tmp_path / "extract_count.txt"
    claude = tmp_path / "claude.py"
    write_claude_script(claude, count_path)
    monkeypatch.setenv("FACTPULL_CLAUDE", str(claude))

    capsys.readouterr()
    rc = build_task.main(["build", "--workspace", str(w)])
    captured = capsys.readouterr()

    assert rc == 0, captured.out + "\n" + captured.err
    assert "Discrepancies: 1 open (unstable 1), 0 accepted, 0 resolved" in captured.out.splitlines(), (
        captured.out + "\n" + captured.err
    )

    con = duckdb.connect(str(duckdb_path), read_only=True)
    try:
        rows = con.execute('SELECT "entity_name" FROM main."open_discrepancy"').fetchall()
    finally:
        con.close()
    assert len(rows) == 1
    assert rows[0][0] == "yellow case"