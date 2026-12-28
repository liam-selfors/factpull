# hotdocs-criterion: sha256:8ca9979825cdd5a3ad866ce7446eaadb5674a576107ab18e0b6c2b50fc7871d1
import importlib.util
import os
import shutil
import stat
import sys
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


def _dep_path(slug):
    module_name = slug.replace("-", "_")
    local = Path.cwd() / "gen" / slug
    if local.is_dir():
        base = local
    else:
        gen = next(p for p in Path(build_task.__file__).resolve().parents if p.name == "gen")
        base = gen / slug
    flat = base / (module_name + ".py")
    if flat.is_file():
        return flat
    return base / module_name / "__init__.py"


def _load_dep(slug):
    module_name = slug.replace("-", "_")
    return load_module(str(_dep_path(slug)), module_name)


def _duck_type(logical):
    t = logical.strip().lower()
    if t.startswith("string"):
        return "VARCHAR"
    if t == "bigint":
        return "BIGINT"
    if t == "integer":
        return "INTEGER"
    if t == "smallint":
        return "SMALLINT"
    if t.startswith("decimal"):
        return t.upper()
    if t == "timestamp_tz":
        return "TIMESTAMPTZ"
    if t == "timestamp":
        return "TIMESTAMP"
    if t == "boolean":
        return "BOOLEAN"
    if t == "date":
        return "DATE"
    if t == "float64":
        return "DOUBLE"
    if t == "float32":
        return "REAL"
    return "VARCHAR"


def _q(name):
    return '"' + str(name).replace('"', '""') + '"'


def _write_fake_dmt(tmp_path, log, template):
    script = tmp_path / "fake_dmt.py"
    src = (
        "#!" + sys.executable + "\n"
        "import os\n"
        "import shutil\n"
        "import sys\n"
        "LOG = " + repr(str(log)) + "\n"
        "TEMPLATE = " + repr(str(template)) + "\n"
        "cmd = sys.argv[1] if len(sys.argv) > 1 else ''\n"
        "with open(LOG, 'a', encoding='utf-8') as fh:\n"
        "    fh.write(cmd + '\\n')\n"
        "if cmd == 'apply' and os.path.exists(TEMPLATE):\n"
        "    target = None\n"
        "    with open('profiles.yml', encoding='utf-8') as fh:\n"
        "        for line in fh:\n"
        "            s = line.strip()\n"
        "            if s.startswith('path:'):\n"
        "                v = s[len('path:'):].strip()\n"
        "                if len(v) >= 2 and v[0] == v[-1] and v[0] == chr(39):\n"
        "                    v = v[1:-1].replace(chr(39) + chr(39), chr(39))\n"
        "                elif len(v) >= 2 and v[0] == v[-1] and v[0] == chr(34):\n"
        "                    v = v[1:-1]\n"
        "                target = v\n"
        "                break\n"
        "    if target:\n"
        "        shutil.copyfile(TEMPLATE, target)\n"
        "if cmd == 'test':\n"
        "    print('Tests: 1 passed, 0 failed, 0 errored')\n"
        "sys.exit(0)\n"
    )
    script.write_text(src, encoding="utf-8")
    script.chmod(script.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return script


def test_ac_build_004(tmp_path, monkeypatch, capsys):
    w = tmp_path / "ws"
    sources = w / "sources"
    sources.mkdir(parents=True)
    (sources / "standup.vtt").write_text(
        "WEBVTT\n\n00:00:01.000 --> 00:00:02.000\n<v Ada>We ship Friday.\n", encoding="utf-8"
    )
    duckdb_path = tmp_path / "out.duckdb"
    toml = (
        "[sources]\n"
        "paths = [\"sources\"]\n"
        "\n"
        "[model]\n"
        "provider = \"none\"\n"
        "\n"
        "[output]\n"
        "duckdb_path = " + repr(str(duckdb_path)) + "\n"
    )
    (w / "factpull.toml").write_text(toml, encoding="utf-8")

    # Build the conversation model for the same source, as the build would.
    source_discovery = _load_dep("source-discovery")
    conversation_pipeline = _load_dep("conversation-pipeline")
    discovered = source_discovery.discover([str(sources)], [], str(w))
    conv_sources = [s for s in discovered if conversation_pipeline.is_conversation_source(s)]
    assert len(conv_sources) == 1
    ledger_dir = tmp_path / "fresh_ledger"
    ledger_dir.mkdir()
    conv = conversation_pipeline.build_conversations(
        conv_sources, model=None, ledger_dir=str(ledger_dir)
    )
    model = field(conv, "model")
    entity_types = list(field(model, "entity_types"))
    relationships = list(field(model, "relationships"))
    n_entities = len(entity_types)
    n_relationships = len(relationships)

    # Template DuckDB holding every table the conversation model names.
    template = tmp_path / "template.duckdb"
    con = duckdb.connect(str(template))
    try:
        for et in entity_types:
            cols = []
            for f in field(et, "fields"):
                cols.append(_q(field(f, "name")) + " " + _duck_type(field(f, "type")))
            con.execute(
                "CREATE TABLE main." + _q(field(et, "name")) + " (" + ", ".join(cols) + ")"
            )
    finally:
        con.close()

    log = tmp_path / "dmt.log"
    fake = _write_fake_dmt(tmp_path, log, template)
    monkeypatch.setenv("FACTPULL_DMT", str(fake))

    capsys.readouterr()
    code = build_task.main(["build", "--workspace", str(w)])
    captured = capsys.readouterr()
    assert code == 0, captured.err

    lines = captured.out.splitlines()
    assert len(lines) >= 4, captured.out
    assert lines[0] == "Read 0 table(s) from 0 source(s); skipped 0 source(s) of other kinds"
    assert lines[1] == (
        "Read 1 conversation(s) with 1 message(s) from 1 source(s); 0 fact(s) kept, 0 rejected"
    )
    assert lines[2] == "Discrepancies: 0 open, 0 accepted, 0 resolved"
    expected_prefix = (
        "Model: " + str(n_entities) + " entities, " + str(n_relationships) + " relationships -> "
    )
    assert lines[3].startswith(expected_prefix), lines[3]

    con = duckdb.connect(str(duckdb_path), read_only=True)
    try:
        rows = con.execute('SELECT "text" FROM main."message"').fetchall()
    finally:
        con.close()
    assert rows == [("We ship Friday.",)]

    logged = [l for l in log.read_text(encoding="utf-8").splitlines() if l]
    wanted = ["compile", "plan", "apply", "test"]
    pos = 0
    for entry in logged:
        if pos < len(wanted) and entry == wanted[pos]:
            pos += 1
    assert pos == len(wanted), logged