# hotdocs-criterion: sha256:04a59f5a7b022e8ce6952b3e2a53a860764f0d2c6455a1c7e0343eac889e8e84
import importlib.util
import os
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
        try:
            if Path(existing.__file__).resolve() == path.resolve():
                return existing
        except OSError:
            pass
    return load_module(str(path), module_name)


def _duck_type(logical):
    t = str(logical).strip().lower()
    if t.startswith("string") or t == "json":
        return "VARCHAR"
    if t == "bigint":
        return "BIGINT"
    if t == "integer":
        return "INTEGER"
    if t == "smallint":
        return "SMALLINT"
    if t.startswith("decimal"):
        return "DECIMAL" + str(logical).strip()[len("decimal"):]
    if t == "timestamp_tz":
        return "TIMESTAMPTZ"
    if t == "timestamp":
        return "TIMESTAMP"
    if t == "boolean":
        return "BOOLEAN"
    if t == "date":
        return "DATE"
    if t == "float32":
        return "REAL"
    if t == "float64":
        return "DOUBLE"
    return "VARCHAR"


def _quote(name):
    return '"' + str(name).replace('"', '""') + '"'


def _write_fake_dmt(tmp_path, log_path, template_path):
    lines = [
        "#!" + sys.executable,
        "import os",
        "import shutil",
        "import sys",
        "LOG = " + repr(str(log_path)),
        "TEMPLATE = " + repr(str(template_path)),
        "cmd = sys.argv[1] if len(sys.argv) > 1 else ''",
        "with open(LOG, 'a', encoding='utf-8') as f:",
        "    f.write(cmd + chr(10))",
        "def db_path():",
        "    with open('profiles.yml', encoding='utf-8') as f:",
        "        for line in f:",
        "            s = line.strip()",
        "            if s.startswith('path:'):",
        "                v = s[len('path:'):].strip()",
        "                if len(v) >= 2 and v[0] == v[-1] and v[0] == chr(39):",
        "                    v = v[1:-1].replace(chr(39) + chr(39), chr(39))",
        "                elif len(v) >= 2 and v[0] == v[-1] and v[0] == chr(34):",
        "                    v = v[1:-1]",
        "                return v",
        "    return None",
        "if cmd == 'apply' and os.path.exists(TEMPLATE):",
        "    target = db_path()",
        "    if target:",
        "        shutil.copyfile(TEMPLATE, target)",
        "if cmd == 'test':",
        "    print('Tests: 1 passed, 0 failed, 0 errored')",
        "sys.exit(0)",
    ]
    script = tmp_path / "fake_dmt.py"
    script.write_text("\n".join(lines) + "\n", encoding="utf-8")
    script.chmod(script.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return script


def test_ac_build_006(tmp_path, monkeypatch, capsys):
    w = tmp_path / "ws"
    sources = w / "sources"
    (sources / "sub1").mkdir(parents=True)
    (sources / "sub2").mkdir(parents=True)
    (sources / "t.csv").write_bytes(b"id\n1\n")
    (sources / "sub1" / "t.csv").write_bytes(b"id\n2\n")
    (sources / "sub2" / "t.csv").write_bytes(b"id\n3\n")
    (sources / "standup.vtt").write_bytes(
        b"WEBVTT\n\n00:00:01.000 --> 00:00:02.000\n<v Ada>We ship Friday.\n"
    )
    duckdb_path = tmp_path / "factpull.duckdb"
    toml = (
        "[sources]\n"
        "paths = [\"sources\"]\n"
        "\n"
        "[model]\n"
        "provider = \"none\"\n"
        "\n"
        "[output]\n"
        "duckdb_path = " + '"' + str(duckdb_path).replace("\\", "\\\\").replace('"', '\\"') + '"' + "\n"
    )
    (w / "factpull.toml").write_text(toml, encoding="utf-8")

    # Conversation model, from the real pipeline, for standup.vtt.
    tool_root = str(_gen_dir().parent)
    source_discovery = _load_dep("source-discovery")
    conversation_pipeline = _load_dep("conversation-pipeline")
    discovered = source_discovery.discover([str(sources)], [], str(w), repo_root=tool_root)
    conv_sources = [s for s in discovered if conversation_pipeline.is_conversation_source(s)]
    assert len(conv_sources) == 1
    probe_ledger = tmp_path / "probe_ledger"
    probe_ledger.mkdir()
    conv = conversation_pipeline.build_conversations(
        conv_sources,
        model=None,
        reserved=["t", "t_2", "t_3"],
        ledger_dir=str(probe_ledger),
        now="2026-01-01T00:00:00Z",
        repo_root=tool_root,
    )
    conv_model = field(conv, "model")
    entity_types = list(field(conv_model, "entity_types"))
    e_count = len(entity_types)

    # Template DuckDB file with every table the build loads.
    template = tmp_path / "template.duckdb"
    con = duckdb.connect(str(template))
    try:
        for name in ("t", "t_2", "t_3"):
            con.execute("CREATE TABLE main." + _quote(name) + " (id BIGINT)")
        for et in entity_types:
            cols = []
            for f in field(et, "fields"):
                cols.append(_quote(field(f, "name")) + " " + _duck_type(field(f, "type")))
            con.execute(
                "CREATE TABLE main." + _quote(field(et, "name")) + " (" + ", ".join(cols) + ")"
            )
    finally:
        con.close()

    log_path = tmp_path / "dmt.log"
    script = _write_fake_dmt(tmp_path, log_path, template)
    monkeypatch.setenv("FACTPULL_DMT", str(script))

    capsys.readouterr()
    rc = build_task.main(["build", "--workspace", str(w)])
    captured = capsys.readouterr()

    assert rc == 0, captured.err
    lines = captured.out.splitlines()
    assert len(lines) >= 4, captured.out
    assert lines[0].startswith("Read 3 table(s) from 3 source(s)"), captured.out
    assert lines[1].startswith("Read 1 conversation(s) with 1 message(s)"), captured.out
    assert lines[2].startswith("Discrepancies: 0 open, 0 accepted, 0 resolved"), captured.out
    assert lines[3].startswith("Model: " + str(3 + e_count) + " entities, "), captured.out

    con = duckdb.connect(str(duckdb_path), read_only=True)
    try:
        for name in ("t", "t_2", "t_3"):
            count = con.execute("SELECT count(*) FROM main." + _quote(name)).fetchone()[0]
            assert count == 1, name
        rows = con.execute('SELECT "text" FROM main.message').fetchall()
        assert rows == [("We ship Friday.",)]
    finally:
        con.close()