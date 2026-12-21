# hotdocs-criterion: sha256:1f37e7c1b232bc2d046772ac8632b6ca32ee778ddbaf95c50031413dba3bf70b
import importlib.util
import json
import os
import stat
import sys
from pathlib import Path

import build_task


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def _gen_dir():
    return next(p for p in Path(build_task.__file__).resolve().parents if p.name == "gen")


def _load_dep(slug):
    gen = _gen_dir()
    module_name = slug.replace("-", "_")
    base = gen / slug
    flat = base / (module_name + ".py")
    path = flat if flat.is_file() else base / module_name / "__init__.py"
    existing = sys.modules.get(module_name)
    if existing is not None and getattr(existing, "__file__", None):
        if Path(existing.__file__).resolve() == path.resolve():
            return existing
    return load_module(str(path), module_name)


VTT_TEXT = "WEBVTT\n\n00:00:01.000 --> 00:00:02.000\n<v Ada>We ship Friday. Risk: the yellow case.\n"

FACT_DECISION = {
    "kind": "entity",
    "entity_type": "decision",
    "entity_name": "ship Friday",
    "quote": "ship Friday",
    "confidence": 0.9,
}
FACT_RISK = {
    "kind": "entity",
    "entity_type": "risk",
    "entity_name": "yellow case",
    "quote": "the yellow case",
    "confidence": 0.9,
}


def _result(structured):
    return json.dumps({"type": "result", "is_error": False, "structured_output": structured})


PAIRS_OUT = _result({"pairs": []})
GROUPS_OUT = _result({"groups": []})
LINKS_OUT = _result({"links": []})
FIRST_OUT = _result({"facts": [FACT_DECISION, FACT_RISK]})
LATER_OUT = _result({"facts": [FACT_DECISION]})


def _write_exec(path, text):
    path.write_text(text, encoding="utf-8")
    path.chmod(path.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)


def _llm_script(counter_path, first_out, later_out):
    return (
        "#!" + sys.executable + "\n"
        "import sys\n"
        "args = sys.argv[1:]\n"
        "schema = ''\n"
        "for i, a in enumerate(args):\n"
        "    if a == '--json-schema' and i + 1 < len(args):\n"
        "        schema = args[i + 1]\n"
        "    elif a.startswith('--json-schema='):\n"
        "        schema = a[len('--json-schema='):]\n"
        "if 'pairs' in schema:\n"
        "    print(" + repr(PAIRS_OUT) + ")\n"
        "elif 'groups' in schema:\n"
        "    print(" + repr(GROUPS_OUT) + ")\n"
        "elif 'links' in schema:\n"
        "    print(" + repr(LINKS_OUT) + ")\n"
        "else:\n"
        "    path = " + repr(str(counter_path)) + "\n"
        "    try:\n"
        "        with open(path, encoding='utf-8') as f:\n"
        "            n = len(f.read().splitlines())\n"
        "    except FileNotFoundError:\n"
        "        n = 0\n"
        "    with open(path, 'a', encoding='utf-8') as f:\n"
        "        f.write('call\\n')\n"
        "    if n == 0:\n"
        "        print(" + repr(first_out) + ")\n"
        "    else:\n"
        "        print(" + repr(later_out) + ")\n"
        "sys.exit(0)\n"
    )


def _dmt_script(log_path):
    return (
        "#!" + sys.executable + "\n"
        "import sys\n"
        "cmd = sys.argv[1] if len(sys.argv) > 1 else ''\n"
        "with open(" + repr(str(log_path)) + ", 'a', encoding='utf-8') as f:\n"
        "    f.write(cmd + '\\n')\n"
        "if cmd == 'test':\n"
        "    print('Tests: 1 passed, 0 failed, 0 errored')\n"
        "sys.exit(0)\n"
    )


def _duck_type(logical):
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
    if low == "float64":
        return "DOUBLE"
    if low == "float32":
        return "REAL"
    if low == "date":
        return "DATE"
    return "VARCHAR"


def _quote_ident(name):
    return '"' + str(name).replace('"', '""') + '"'


def test_ac_build_008_unstable_discrepancy_reported_and_loaded(tmp_path, monkeypatch, capsys):
    import duckdb

    ws = tmp_path / "ws"
    sources_dir = ws / "sources"
    sources_dir.mkdir(parents=True)
    (sources_dir / "standup.vtt").write_text(VTT_TEXT, encoding="utf-8")

    duckdb_path = tmp_path / "factpull.duckdb"
    toml = (
        "[model]\n"
        "provider = \"anthropic\"\n"
        "\n"
        "[extract]\n"
        "passes = 2\n"
        "\n"
        "[output]\n"
        "duckdb_path = " + json.dumps(str(duckdb_path)) + "\n"
    )
    (ws / "factpull.toml").write_text(toml, encoding="utf-8")

    dmt_log = tmp_path / "dmt.log"
    dmt_path = tmp_path / "fake_dmt"
    _write_exec(dmt_path, _dmt_script(dmt_log))
    monkeypatch.setenv("FACTPULL_DMT", str(dmt_path))

    # --- Fixture: build the conversation model with the first call's facts ---
    repo_root = str(_gen_dir().parent)
    source_discovery = _load_dep("source-discovery")
    conversation_pipeline = _load_dep("conversation-pipeline")

    fixture_llm = tmp_path / "fixture_claude"
    _write_exec(fixture_llm, _llm_script(tmp_path / "fixture_count.txt", FIRST_OUT, FIRST_OUT))
    monkeypatch.setenv("FACTPULL_CLAUDE", str(fixture_llm))

    sources = source_discovery.discover([str(sources_dir)], [], str(ws), repo_root=repo_root)
    conv_sources = [s for s in sources if conversation_pipeline.is_conversation_source(s)]
    assert len(conv_sources) == 1

    fixture_ledger = tmp_path / "fixture_ledger"
    fixture_ledger.mkdir()
    fixture_cache = tmp_path / "fixture_cache"
    conv = conversation_pipeline.build_conversations(
        conv_sources,
        model="m",
        cache_dir=str(fixture_cache),
        passes=2,
        ledger_dir=str(fixture_ledger),
        now="2026-01-01T00:00:00Z",
        repo_root=repo_root,
    )
    model = field(conv, "model")

    con = duckdb.connect(str(duckdb_path))
    try:
        for et in field(model, "entity_types"):
            cols = []
            for f in field(et, "fields"):
                cols.append(_quote_ident(field(f, "name")) + " " + _duck_type(field(f, "type")))
            con.execute(
                "CREATE TABLE IF NOT EXISTS main." + _quote_ident(field(et, "name"))
                + " (" + ", ".join(cols) + ")"
            )
    finally:
        con.close()

    # --- The build under test ---
    main_llm = tmp_path / "fake_claude"
    _write_exec(main_llm, _llm_script(tmp_path / "extract_count.txt", FIRST_OUT, LATER_OUT))
    monkeypatch.setenv("FACTPULL_CLAUDE", str(main_llm))

    capsys.readouterr()
    rc = build_task.main(["build", "--workspace", str(ws)])
    out, err = capsys.readouterr()

    assert rc == 0, "stdout:\n" + out + "\nstderr:\n" + err
    lines = out.splitlines()
    assert "Discrepancies: 1 open (unstable 1), 0 accepted, 0 resolved" in lines, (
        "stdout:\n" + out + "\nstderr:\n" + err
    )

    con = duckdb.connect(str(duckdb_path))
    try:
        rows = con.execute("SELECT entity_name FROM main.open_discrepancy").fetchall()
    finally:
        con.close()
    assert len(rows) == 1, rows
    assert rows[0][0] == "yellow case"