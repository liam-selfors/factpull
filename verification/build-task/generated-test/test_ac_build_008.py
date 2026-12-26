# hotdocs-criterion: sha256:d5d05e8e55ebea803e5b3141dd12dd096ccdbbb4e24380ab565f973bd37f0553
import hashlib
import importlib.util
import json
import os
import stat
import sys
from pathlib import Path
from types import SimpleNamespace

import duckdb

import build_task


TRANSCRIPT = "WEBVTT\n\n00:00:01.000 --> 00:00:02.000\n<v Ada>We ship Friday. Risk: the yellow case.\n"

FACTS = [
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
    os.chmod(str(path), os.stat(str(path)).st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)


def write_claude(path, count_path):
    lines = [
        "#!" + sys.executable,
        "import json",
        "import os",
        "import sys",
        "FACTS = " + repr(FACTS),
        "COUNT = " + repr(None if count_path is None else str(count_path)),
        "args = sys.argv[1:]",
        "schema = ''",
        "for i, a in enumerate(args):",
        "    if a == '--json-schema' and i + 1 < len(args):",
        "        schema = args[i + 1]",
        "    elif a.startswith('--json-schema='):",
        "        schema = a[len('--json-schema='):]",
        "def out(so):",
        "    sys.stdout.write(json.dumps({'type': 'result', 'is_error': False, 'structured_output': so}) + '\\n')",
        "    sys.stdout.flush()",
        "    sys.exit(0)",
        "if 'pairs' in schema:",
        "    out({'pairs': []})",
        "if 'groups' in schema:",
        "    out({'groups': []})",
        "if 'links' in schema:",
        "    out({'links': []})",
        "if COUNT is None:",
        "    out({'facts': FACTS})",
        "n = 0",
        "if os.path.exists(COUNT):",
        "    with open(COUNT) as f:",
        "        text = f.read().strip()",
        "        n = int(text) if text else 0",
        "n += 1",
        "with open(COUNT, 'w') as f:",
        "    f.write(str(n))",
        "if n == 1:",
        "    out({'facts': FACTS})",
        "out({'facts': FACTS[:1]})",
    ]
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    make_executable(path)


def write_dmt(path, log_path, template_path):
    lines = [
        "#!" + sys.executable,
        "import os",
        "import shutil",
        "import sys",
        "LOG = " + repr(str(log_path)),
        "TEMPLATE = " + repr(str(template_path)),
        "cmd = sys.argv[1] if len(sys.argv) > 1 else ''",
        "with open(LOG, 'a') as f:",
        "    f.write(cmd + '\\n')",
        "if cmd == 'apply' and os.path.exists(TEMPLATE):",
        "    target = None",
        "    with open('profiles.yml', encoding='utf-8') as f:",
        "        for line in f:",
        "            s = line.strip()",
        "            if s.startswith('path:'):",
        "                target = s[len('path:'):].strip().strip('\\'').strip('\"')",
        "                break",
        "    if target:",
        "        shutil.copyfile(TEMPLATE, target)",
        "if cmd == 'test':",
        "    print('Tests: 1 passed, 0 failed, 0 errored')",
        "sys.exit(0)",
    ]
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    make_executable(path)


def duck_type(logical):
    t = logical.strip()
    base = t.split("(")[0].strip().lower()
    if base == "string":
        return "VARCHAR"
    if base == "bigint":
        return "BIGINT"
    if base == "decimal":
        return "DECIMAL" + t[len("decimal"):]
    if base == "timestamp_tz":
        return "TIMESTAMPTZ"
    if base == "integer":
        return "INTEGER"
    if base == "smallint":
        return "SMALLINT"
    if base == "boolean":
        return "BOOLEAN"
    if base == "date":
        return "DATE"
    if base == "timestamp":
        return "TIMESTAMP"
    if base == "float64":
        return "DOUBLE"
    if base == "float32":
        return "REAL"
    return "VARCHAR"


def quote_ident(name):
    return '"' + name.replace('"', '""') + '"'


def test_ac_build_008_unstable_discrepancy_reported_and_loaded(tmp_path, monkeypatch, capsys):
    root = str(gen_dir().parent)

    w = tmp_path / "w"
    sources = w / "sources"
    sources.mkdir(parents=True)
    vtt = sources / "standup.vtt"
    vtt.write_bytes(TRANSCRIPT.encode("utf-8"))
    duckdb_path = tmp_path / "factpull.duckdb"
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

    # Template: the conversation model built from standup.vtt with model "m".
    template_claude = tmp_path / "claude_template.py"
    write_claude(template_claude, None)
    monkeypatch.setenv("FACTPULL_CLAUDE", str(template_claude))

    pipeline = load_dependency("conversation-pipeline")
    source = SimpleNamespace(
        source_id="sources/standup.vtt",
        kind="text",
        path=str(vtt.resolve()),
        content_hash=hashlib.sha256(vtt.read_bytes()).hexdigest(),
        media_type="text/vtt",
        meta={},
    )
    template_ledger = tmp_path / "template-ledger"
    template_ledger.mkdir()
    conv = pipeline.build_conversations(
        [source], model="m", passes=2, ledger_dir=str(template_ledger), repo_root=root
    )
    model = field(conv, "model")

    template_path = tmp_path / "template.duckdb"
    con = duckdb.connect(str(template_path))
    try:
        for et in field(model, "entity_types"):
            cols = ", ".join(
                quote_ident(field(f, "name")) + " " + duck_type(field(f, "type"))
                for f in field(et, "fields")
            )
            con.execute("CREATE TABLE main." + quote_ident(field(et, "name")) + " (" + cols + ")")
    finally:
        con.close()

    # The build's model stand-in and fake dmt.
    count_path = tmp_path / "claude_count.txt"
    build_claude = tmp_path / "claude_build.py"
    write_claude(build_claude, count_path)
    monkeypatch.setenv("FACTPULL_CLAUDE", str(build_claude))

    dmt_log = tmp_path / "dmt.log"
    dmt = tmp_path / "fake_dmt.py"
    write_dmt(dmt, dmt_log, template_path)
    monkeypatch.setenv("FACTPULL_DMT", str(dmt))

    capsys.readouterr()
    code = build_task.main(["build", "--workspace", str(w)], repo_root=root)
    out = capsys.readouterr()

    assert code == 0, out.err
    assert "Discrepancies: 1 open (unstable 1), 0 accepted, 0 resolved" in out.out.splitlines(), out.out

    con = duckdb.connect(str(duckdb_path), read_only=True)
    try:
        rows = con.execute("SELECT entity_name FROM main.open_discrepancy").fetchall()
    finally:
        con.close()
    assert rows == [("yellow case",)]