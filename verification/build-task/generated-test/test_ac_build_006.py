# hotdocs-criterion: sha256:29806c7e279d6bdf4b017cbcb3db9d6c62275a00080b6485a6041c01fe9092ed
import hashlib
import importlib.util
import json
import os
import stat
import sys
import tempfile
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


class _Source:
    def __init__(self, source_id, kind, path, content_hash, media_type):
        self.source_id = source_id
        self.kind = kind
        self.path = path
        self.content_hash = content_hash
        self.media_type = media_type
        self.meta = {}


def _duck_type(logical):
    t = str(logical).strip()
    low = t.lower()
    if low.startswith("string"):
        return "VARCHAR"
    if low == "bigint":
        return "BIGINT"
    if low.startswith("decimal"):
        return "DECIMAL" + t[len("decimal"):]
    if low == "timestamp_tz":
        return "TIMESTAMPTZ"
    if low == "integer":
        return "INTEGER"
    if low == "smallint":
        return "SMALLINT"
    if low == "boolean":
        return "BOOLEAN"
    if low == "date":
        return "DATE"
    if low == "timestamp":
        return "TIMESTAMP"
    if low == "float64":
        return "DOUBLE"
    if low == "float32":
        return "REAL"
    return "VARCHAR"


def _q(name):
    return '"' + str(name).replace('"', '""') + '"'


def _load_conversation_pipeline():
    gen = next(p for p in Path(build_task.__file__).resolve().parents if p.name == "gen")
    base = gen / "conversation-pipeline"
    path = base / "conversation_pipeline.py"
    if not path.is_file():
        path = base / "conversation_pipeline" / "__init__.py"
    return load_module(str(path), "conversation_pipeline"), gen.parent


FAKE_DMT_BODY = """
import os
import shutil
import sys

cmd = sys.argv[1] if len(sys.argv) > 1 else ''
with open(LOG, 'a', encoding='utf-8') as f:
    f.write(cmd + chr(10))
if cmd == 'apply' and os.path.exists(TEMPLATE):
    target = None
    if os.path.exists('profiles.yml'):
        with open('profiles.yml', encoding='utf-8') as f:
            for line in f:
                s = line.strip()
                if s.startswith('path:'):
                    v = s[len('path:'):].strip()
                    if len(v) >= 2 and v[0] == v[-1] and v[0] in (chr(34), chr(39)):
                        v = v[1:-1]
                    target = v
    if target:
        shutil.copyfile(TEMPLATE, target)
if cmd == 'test':
    print('Tests: 1 passed, 0 failed, 0 errored')
sys.exit(0)
"""


def test_ac_build_006(tmp_path, monkeypatch, capsys):
    w = tmp_path / "ws"
    sources = w / "sources"
    (sources / "sub1").mkdir(parents=True)
    (sources / "sub2").mkdir(parents=True)
    (sources / "t.csv").write_bytes(b"id\n1\n")
    (sources / "sub1" / "t.csv").write_bytes(b"id\n2\n")
    (sources / "sub2" / "t.csv").write_bytes(b"id\n3\n")
    vtt_bytes = b"WEBVTT\n\n00:00:01.000 --> 00:00:02.000\n<v Ada>We ship Friday.\n"
    vtt_path = sources / "standup.vtt"
    vtt_path.write_bytes(vtt_bytes)

    duckdb_path = tmp_path / "factpull.duckdb"
    toml = (
        "[model]\n"
        "provider = \"none\"\n"
        "\n"
        "[output]\n"
        "duckdb_path = " + json.dumps(str(duckdb_path)) + "\n"
    )
    (w / "factpull.toml").write_text(toml, encoding="utf-8")

    # Conversation model, from the real conversation pipeline.
    cp, repo_root = _load_conversation_pipeline()
    src = _Source(
        "sources/standup.vtt",
        "text",
        str(vtt_path),
        hashlib.sha256(vtt_bytes).hexdigest(),
        "text/vtt",
    )
    ledger_dir = tempfile.mkdtemp(dir=str(tmp_path))
    conv = cp.build_conversations(
        [src],
        model=None,
        ledger_dir=ledger_dir,
        reserved=["t", "t_2", "t_3"],
        repo_root=str(repo_root),
    )
    conv_model = field(conv, "model")

    # Template database with the tables the fake dmt "creates" on apply.
    template = tmp_path / "template.duckdb"
    con = duckdb.connect(str(template))
    try:
        for name in ("t", "t_2", "t_3"):
            con.execute("CREATE TABLE main." + _q(name) + " (id BIGINT)")
        for et in field(conv_model, "entity_types"):
            cols = []
            for fl in field(et, "fields"):
                cols.append(_q(field(fl, "name")) + " " + _duck_type(field(fl, "type")))
            con.execute(
                "CREATE TABLE IF NOT EXISTS main." + _q(field(et, "name"))
                + " (" + ", ".join(cols) + ")"
            )
    finally:
        con.close()

    # Fake dmt.
    log = tmp_path / "dmt.log"
    dmt = tmp_path / "fake_dmt"
    script = (
        "#!" + sys.executable + "\n"
        + "LOG = " + repr(str(log)) + "\n"
        + "TEMPLATE = " + repr(str(template)) + "\n"
        + FAKE_DMT_BODY
    )
    dmt.write_text(script, encoding="utf-8")
    dmt.chmod(dmt.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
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

    assert log.exists()
    assert "apply" in log.read_text(encoding="utf-8").split()

    con = duckdb.connect(str(duckdb_path), read_only=True)
    try:
        for name in ("t", "t_2", "t_3"):
            n = con.execute("SELECT count(*) FROM main." + _q(name)).fetchone()[0]
            assert n == 1, name
        cur = con.execute("SELECT * FROM main.message")
        cols = [d[0] for d in cur.description]
        rows = cur.fetchall()
    finally:
        con.close()
    assert len(rows) == 1, rows
    row = dict(zip(cols, rows[0]))
    if "text" in row:
        assert row["text"] == "We ship Friday."
    else:
        assert "We ship Friday." in rows[0], row