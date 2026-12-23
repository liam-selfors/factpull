# hotdocs-criterion: sha256:50511c5dcb6eb03c07398fb05cce7a65fca943b7a78bbb6f13c3d3358cf744b6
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


def gen_dir():
    return next(p for p in Path(build_task.__file__).resolve().parents if p.name == "gen")


def dependency_path(slug):
    base = gen_dir() / slug
    module_name = slug.replace("-", "_")
    flat = base / (module_name + ".py")
    if flat.is_file():
        return flat
    return base / module_name / "__init__.py"


def duck_type(logical):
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
    if low == "date":
        return "DATE"
    if low == "float64":
        return "DOUBLE"
    if low == "float32":
        return "REAL"
    return "VARCHAR"


def qi(name):
    return '"' + name.replace('"', '""') + '"'


def write_fake_dmt(tmp_path, log, template):
    script_path = tmp_path / "fake_dmt.py"
    script = (
        "#!" + sys.executable + "\n"
        "import os\n"
        "import shutil\n"
        "import sys\n"
        "log = " + repr(str(log)) + "\n"
        "template = " + repr(str(template)) + "\n"
        "cmd = sys.argv[1] if len(sys.argv) > 1 else ''\n"
        "with open(log, 'a', encoding='utf-8') as f:\n"
        "    f.write(cmd + '\\n')\n"
        "if cmd == 'apply' and os.path.exists(template):\n"
        "    path = None\n"
        "    with open('profiles.yml', encoding='utf-8') as f:\n"
        "        for line in f:\n"
        "            s = line.strip()\n"
        "            if s.startswith('path:'):\n"
        "                path = s[len('path:'):].strip().strip(" + repr("'\"") + ")\n"
        "    if path:\n"
        "        shutil.copyfile(template, path)\n"
        "if cmd == 'test':\n"
        "    print('Tests: 1 passed, 0 failed, 0 errored')\n"
        "sys.exit(0)\n"
    )
    script_path.write_text(script, encoding="utf-8")
    script_path.chmod(script_path.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return script_path


def test_ac_build_006(tmp_path, monkeypatch, capsys):
    repo_root = str(gen_dir().parent)

    w = tmp_path / "w"
    w.mkdir()
    duckdb_path = tmp_path / "out.duckdb"
    (w / "factpull.toml").write_text(
        "[model]\n"
        "provider = \"none\"\n"
        "\n"
        "[output]\n"
        "duckdb_path = " + repr(str(duckdb_path)) + "\n",
        encoding="utf-8",
    )
    src = w / "sources"
    (src / "sub1").mkdir(parents=True)
    (src / "sub2").mkdir(parents=True)
    (src / "t.csv").write_text("id\n1\n", encoding="utf-8")
    (src / "sub1" / "t.csv").write_text("id\n2\n", encoding="utf-8")
    (src / "sub2" / "t.csv").write_text("id\n3\n", encoding="utf-8")
    vtt_text = "WEBVTT\n\n00:00:01.000 --> 00:00:02.000\n<v Ada>We ship Friday.\n"
    vtt = src / "standup.vtt"
    vtt.write_text(vtt_text, encoding="utf-8")

    # The conversation model, as conversation-pipeline gives it for standup.vtt.
    cp = load_module(str(dependency_path("conversation-pipeline")), "conversation_pipeline")
    source = types.SimpleNamespace(
        source_id="sources/standup.vtt",
        kind="text",
        path=str(vtt),
        content_hash=hashlib.sha256(vtt.read_bytes()).hexdigest(),
        media_type="text/vtt",
        meta={},
    )
    ledger_dir = tmp_path / "probe_ledger"
    ledger_dir.mkdir()
    cache_dir = tmp_path / "probe_cache"
    cache_dir.mkdir()
    conv = cp.build_conversations(
        [source],
        model=None,
        cache_dir=str(cache_dir),
        reserved=["t", "t_2", "t_3"],
        ledger_dir=str(ledger_dir),
        now="2026-01-01T00:00:00Z",
        repo_root=repo_root,
    )
    conv_model = field(conv, "model")
    entity_types = field(conv_model, "entity_types")

    # Template database with the tables a real dmt apply would create.
    template = tmp_path / "template.duckdb"
    con = duckdb.connect(str(template))
    try:
        for name in ["t", "t_2", "t_3"]:
            con.execute("CREATE TABLE main." + qi(name) + " (id BIGINT)")
        for et in entity_types:
            cols = []
            for f in field(et, "fields"):
                cols.append(qi(field(f, "name")) + " " + duck_type(field(f, "type")))
            con.execute("CREATE TABLE main." + qi(field(et, "name")) + " (" + ", ".join(cols) + ")")
    finally:
        con.close()

    log = tmp_path / "dmt.log"
    fake = write_fake_dmt(tmp_path, log, template)
    monkeypatch.setenv("FACTPULL_DMT", str(fake))

    rc = build_task.main(["build", "--workspace", str(w)], repo_root=repo_root)
    out = capsys.readouterr()

    assert rc == 0, out.err
    lines = out.out.splitlines()
    assert len(lines) >= 4, out.out
    assert lines[0].startswith("Read 3 table(s) from 3 source(s)"), out.out
    assert lines[1].startswith("Read 1 conversation(s) with 1 message(s)"), out.out
    assert lines[2].startswith("Discrepancies: 0 open, 0 accepted, 0 resolved"), out.out
    assert lines[3].startswith("Model: 21 entities, "), out.out

    assert log.is_file()

    con = duckdb.connect(str(duckdb_path), read_only=True)
    try:
        for name in ["t", "t_2", "t_3"]:
            count = con.execute("SELECT count(*) FROM main." + qi(name)).fetchone()[0]
            assert count == 1, name
        rows = con.execute('SELECT "text" FROM main."message"').fetchall()
    finally:
        con.close()
    assert rows == [("We ship Friday.",)]