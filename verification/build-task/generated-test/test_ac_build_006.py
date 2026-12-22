# hotdocs-criterion: sha256:ea2e1763b9cc8d675b7622893a2867311f4fac9804e6401773a737d939d5b9bc
import hashlib
import importlib.util
import os
import stat
import sys
from pathlib import Path
from types import SimpleNamespace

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
    return load_module(str(path), module_name)


def _duck_type(logical):
    t = logical.strip()
    base = t.split("(", 1)[0].strip().lower()
    params = t[len(t.split("(", 1)[0]):].strip()
    if base == "string":
        return "VARCHAR"
    if base == "bigint":
        return "BIGINT"
    if base == "decimal":
        return "DECIMAL" + params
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
    if base in ("float64", "double"):
        return "DOUBLE"
    if base == "float32":
        return "REAL"
    return "VARCHAR"


def _quote(name):
    return '"' + name.replace('"', '""') + '"'


def _write_fake_dmt(tmp_path, log_path, template_path):
    script = tmp_path / "fake_dmt"
    src = (
        "#!" + sys.executable + "\n"
        "import os\n"
        "import shutil\n"
        "import sys\n"
        "LOG = " + repr(str(log_path)) + "\n"
        "TEMPLATE = " + repr(str(template_path)) + "\n"
        "cmd = sys.argv[1] if len(sys.argv) > 1 else ''\n"
        "with open(LOG, 'a') as f:\n"
        "    f.write(cmd + '\\n')\n"
        "if cmd == 'apply' and os.path.exists(TEMPLATE):\n"
        "    target = None\n"
        "    with open('profiles.yml', encoding='utf-8') as f:\n"
        "        for line in f:\n"
        "            s = line.strip()\n"
        "            if s.startswith('path:'):\n"
        "                v = s[len('path:'):].strip()\n"
        "                if len(v) >= 2 and v[0] == v[-1] and v[0] in ('\\'', '\"'):\n"
        "                    v = v[1:-1]\n"
        "                target = v\n"
        "    if target:\n"
        "        shutil.copyfile(TEMPLATE, target)\n"
        "if cmd == 'test':\n"
        "    print('Tests: 1 passed, 0 failed, 0 errored')\n"
        "sys.exit(0)\n"
    )
    script.write_text(src, encoding="utf-8")
    script.chmod(script.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return script


VTT = "WEBVTT\n\n00:00:01.000 --> 00:00:02.000\n<v Ada>We ship Friday.\n"


def test_ac_build_006(tmp_path, monkeypatch, capsys):
    import duckdb

    w = tmp_path / "ws"
    sources = w / "sources"
    (sources / "sub1").mkdir(parents=True)
    (sources / "sub2").mkdir(parents=True)
    (sources / "t.csv").write_bytes(b"id\n1\n")
    (sources / "sub1" / "t.csv").write_bytes(b"id\n2\n")
    (sources / "sub2" / "t.csv").write_bytes(b"id\n3\n")
    vtt_path = sources / "standup.vtt"
    vtt_path.write_bytes(VTT.encode("utf-8"))

    duckdb_path = tmp_path / "out.duckdb"
    toml = (
        "[model]\n"
        "provider = " + repr("none") + "\n"
        "\n"
        "[output]\n"
        "duckdb_path = " + repr(str(duckdb_path)) + "\n"
    )
    (w / "factpull.toml").write_text(toml, encoding="utf-8")

    # Conversation model from the conversation pipeline.
    gen = _gen_dir()
    conv_pipeline = _load_dep("conversation-pipeline")
    vtt_bytes = vtt_path.read_bytes()
    conv_source = SimpleNamespace(
        source_id="sources/standup.vtt",
        kind="text",
        path=str(vtt_path),
        content_hash=hashlib.sha256(vtt_bytes).hexdigest(),
        media_type="text/vtt",
        meta={},
    )
    probe_ledger = tmp_path / "probe_ledger"
    probe_ledger.mkdir()
    conv = conv_pipeline.build_conversations(
        [conv_source],
        model=None,
        reserved=["t", "t_2", "t_3"],
        ledger_dir=str(probe_ledger),
        now="2026-01-01T00:00:00Z",
        repo_root=str(gen.parent),
    )
    conv_model = field(conv, "model")

    template = tmp_path / "template.duckdb"
    con = duckdb.connect(str(template))
    try:
        for name in ("t", "t_2", "t_3"):
            con.execute("CREATE TABLE main." + _quote(name) + " (" + _quote("id") + " BIGINT)")
        for et in field(conv_model, "entity_types"):
            cols = []
            for fd in field(et, "fields"):
                cols.append(_quote(field(fd, "name")) + " " + _duck_type(field(fd, "type")))
            con.execute(
                "CREATE TABLE IF NOT EXISTS main." + _quote(field(et, "name"))
                + " (" + ", ".join(cols) + ")"
            )
    finally:
        con.close()

    log_path = tmp_path / "dmt.log"
    dmt = _write_fake_dmt(tmp_path, log_path, template)
    monkeypatch.setenv("FACTPULL_DMT", str(dmt))

    capsys.readouterr()
    rc = build_task.main(["build", "--workspace", str(w)])
    out, err = capsys.readouterr()

    assert rc == 0, "stdout:\n" + out + "\nstderr:\n" + err
    lines = out.splitlines()
    assert len(lines) >= 4, out
    assert lines[0].startswith("Read 3 table(s) from 3 source(s)"), out
    assert lines[1].startswith("Read 1 conversation(s) with 1 message(s)"), out
    assert lines[2].startswith("Discrepancies: 0 open, 0 accepted, 0 resolved"), out
    assert lines[3].startswith("Model: 20 entities, "), out

    assert log_path.read_text().splitlines()[:3] == ["compile", "plan", "apply"]

    con = duckdb.connect(str(duckdb_path), read_only=True)
    try:
        for name in ("t", "t_2", "t_3"):
            count = con.execute("SELECT count(*) FROM main." + _quote(name)).fetchone()[0]
            assert count == 1, name
        rows = con.execute("SELECT " + _quote("text") + " FROM main." + _quote("message")).fetchall()
        assert rows == [("We ship Friday.",)]
    finally:
        con.close()