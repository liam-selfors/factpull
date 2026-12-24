# hotdocs-criterion: sha256:d10515045ef3b0328f39b731c3d86d17d5a479eac6745b3cbf73109888cbb6d9
import hashlib
import importlib.util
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


def _dependency_path(slug):
    module_name = slug.replace("-", "_")
    local = Path(".") / "gen" / slug
    if local.is_dir():
        base = local
    else:
        gen = next(p for p in Path(build_task.__file__).resolve().parents if p.name == "gen")
        base = gen / slug
    flat = base / (module_name + ".py")
    if flat.is_file():
        return flat.resolve(), module_name
    return (base / module_name / "__init__.py").resolve(), module_name


def _load_dependency(slug):
    path, module_name = _dependency_path(slug)
    existing = sys.modules.get(module_name)
    if existing is not None and getattr(existing, "__file__", None):
        try:
            if Path(existing.__file__).resolve() == path:
                return existing
        except OSError:
            pass
    return load_module(str(path), module_name)


def _duck_type(logical):
    t = logical.strip().lower()
    if t.startswith("string"):
        return "VARCHAR"
    if t == "bigint":
        return "BIGINT"
    if t.startswith("decimal"):
        return "DECIMAL" + t[len("decimal"):]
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
        return "REAL"
    return "VARCHAR"


def _quote(name):
    return '"' + name.replace('"', '""') + '"'


def _write_fake_dmt(tmp_path, template, log):
    script = tmp_path / "fake_dmt"
    lines = [
        "#!" + sys.executable,
        "import os",
        "import shutil",
        "import sys",
        "LOG = " + repr(str(log)),
        "TEMPLATE = " + repr(str(template)),
        "arg = sys.argv[1] if len(sys.argv) > 1 else ''",
        "with open(LOG, 'a', encoding='utf-8') as f:",
        "    f.write(arg + '\\n')",
        "if arg == 'apply' and os.path.exists(TEMPLATE):",
        "    dest = None",
        "    with open('profiles.yml', encoding='utf-8') as f:",
        "        for line in f:",
        "            s = line.strip()",
        "            if s.startswith('path:'):",
        "                dest = s[len('path:'):].strip().strip('\"').strip(\"'\")",
        "    if dest:",
        "        shutil.copyfile(TEMPLATE, dest)",
        "if arg == 'test':",
        "    print('Tests: 1 passed, 0 failed, 0 errored')",
        "sys.exit(0)",
    ]
    script.write_text("\n".join(lines) + "\n", encoding="utf-8")
    script.chmod(script.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return script


def test_ac_build_006(tmp_path, monkeypatch, capsys):
    w = tmp_path / "ws"
    w.mkdir()
    duckdb_path = tmp_path / "out.duckdb"
    toml = (
        "[sources]\n"
        "paths = [\"sources\"]\n"
        "\n"
        "[model]\n"
        "provider = \"none\"\n"
        "\n"
        "[output]\n"
        "duckdb_path = " + '"' + str(duckdb_path).replace("\\", "\\\\") + '"' + "\n"
    )
    (w / "factpull.toml").write_text(toml, encoding="utf-8")

    src = w / "sources"
    (src / "sub1").mkdir(parents=True)
    (src / "sub2").mkdir(parents=True)
    (src / "t.csv").write_bytes(b"id\n1\n")
    (src / "sub1" / "t.csv").write_bytes(b"id\n2\n")
    (src / "sub2" / "t.csv").write_bytes(b"id\n3\n")
    vtt_bytes = b"WEBVTT\n\n00:00:01.000 --> 00:00:02.000\n<v Ada>We ship Friday.\n"
    vtt_path = src / "standup.vtt"
    vtt_path.write_bytes(vtt_bytes)

    # The conversation model, from the real conversation-pipeline.
    pipeline = _load_dependency("conversation-pipeline")
    source = types.SimpleNamespace(
        source_id="sources/standup.vtt",
        kind="text",
        path=str(vtt_path),
        content_hash=hashlib.sha256(vtt_bytes).hexdigest(),
        media_type="text/vtt",
        meta={},
    )
    ledger_dir = tmp_path / "pre_ledger"
    ledger_dir.mkdir()
    conv = pipeline.build_conversations(
        [source],
        model=None,
        ledger_dir=str(ledger_dir),
        now="2026-01-01T00:00:00Z",
    )
    conv_model = field(conv, "model")

    template = tmp_path / "template.duckdb"
    con = duckdb.connect(str(template))
    try:
        for name in ("t", "t_2", "t_3"):
            con.execute("CREATE TABLE main." + _quote(name) + " (id BIGINT)")
        for et in field(conv_model, "entity_types"):
            cols = ", ".join(
                _quote(field(f, "name")) + " " + _duck_type(field(f, "type"))
                for f in field(et, "fields")
            )
            con.execute("CREATE TABLE main." + _quote(field(et, "name")) + " (" + cols + ")")
    finally:
        con.close()

    log = tmp_path / "dmt.log"
    fake = _write_fake_dmt(tmp_path, template, log)
    monkeypatch.setenv("FACTPULL_DMT", str(fake))

    capsys.readouterr()
    rc = build_task.main(["build", "--workspace", str(w)])
    out = capsys.readouterr()

    assert rc == 0, out.err
    lines = out.out.splitlines()
    assert len(lines) >= 4, out.out
    assert lines[0].startswith("Read 3 table(s) from 3 source(s)"), out.out
    assert lines[1].startswith("Read 1 conversation(s) with 1 message(s)"), out.out
    assert lines[2].startswith("Discrepancies: 0 open, 0 accepted, 0 resolved"), out.out
    assert lines[3].startswith("Model: 21 entities, "), out.out

    assert log.is_file()
    assert "apply" in log.read_text(encoding="utf-8").split()

    con = duckdb.connect(str(duckdb_path), read_only=True)
    try:
        for name in ("t", "t_2", "t_3"):
            n = con.execute("SELECT count(*) FROM main." + _quote(name)).fetchone()[0]
            assert n == 1, name
        rows = con.execute("SELECT " + _quote("text") + " FROM main.message").fetchall()
        assert rows == [("We ship Friday.",)]
    finally:
        con.close()