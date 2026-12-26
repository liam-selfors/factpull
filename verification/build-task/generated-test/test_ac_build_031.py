# hotdocs-criterion: sha256:4d65c6cd318a2efb2379f49c52562dd166432d0d31379fcd326d65206871a4a1
import json
import os
import stat
import sys
import zipfile

import duckdb

import build_task


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def make_fake_dmt(tmp_path):
    log_path = tmp_path / "dmt.log"
    template = tmp_path / "template.duckdb"
    script = tmp_path / "fake_dmt.py"
    source = (
        "#!" + sys.executable + "\n"
        "import os\n"
        "import shutil\n"
        "import sys\n"
        "LOG = " + repr(str(log_path)) + "\n"
        "TEMPLATE = " + repr(str(template)) + "\n"
        "cmd = sys.argv[1] if len(sys.argv) > 1 else ''\n"
        "with open(LOG, 'a', encoding='utf-8') as f:\n"
        "    f.write(cmd + '\\n')\n"
        "if cmd == 'apply' and os.path.exists(TEMPLATE):\n"
        "    path = None\n"
        "    with open('profiles.yml', encoding='utf-8') as f:\n"
        "        for line in f:\n"
        "            s = line.strip()\n"
        "            if s.startswith('path:'):\n"
        "                path = s[len('path:'):].strip()\n"
        "    if path is not None:\n"
        "        if len(path) >= 2 and path[0] == \"'\" and path[-1] == \"'\":\n"
        "            path = path[1:-1].replace(\"''\", \"'\")\n"
        "        elif len(path) >= 2 and path[0] == '\"' and path[-1] == '\"':\n"
        "            path = path[1:-1].replace('\\\\\\\\', '\\\\')\n"
        "        shutil.copyfile(TEMPLATE, path)\n"
        "if cmd == 'test':\n"
        "    print('Tests: 1 passed, 0 failed, 0 errored')\n"
        "sys.exit(0)\n"
    )
    script.write_text(source, encoding="utf-8")
    script.chmod(script.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return script


def make_workspace(tmp_path, provider_none=False):
    ws = tmp_path / "ws"
    (ws / "sources").mkdir(parents=True)
    db = tmp_path / "factpull.duckdb"
    text = '[sources]\npaths = ["sources"]\n\n'
    if provider_none:
        text = text + '[model]\nprovider = "none"\n\n'
    text = text + "[output]\nduckdb_path = " + json.dumps(str(db)) + "\n"
    (ws / "factpull.toml").write_text(text, encoding="utf-8")
    return ws, db


def make_template(tmp_path, statements):
    con = duckdb.connect(str(tmp_path / "template.duckdb"))
    try:
        for s in statements:
            con.execute(s)
    finally:
        con.close()


def read_rows(db, table):
    con = duckdb.connect(str(db), read_only=True)
    try:
        return sorted(con.execute("SELECT * FROM main." + table).fetchall())
    finally:
        con.close()


def test_lone_surrogate_in_tree_source_is_replaced_and_reported(tmp_path, monkeypatch, capsys):
    ws, db = make_workspace(tmp_path)
    (ws / "sources" / "items.json").write_bytes(
        b'[{"id": 1, "sku": "A1\\ud83d"}, {"id": 2, "sku": "B2"}]'
    )
    make_template(tmp_path, ["CREATE TABLE main.items (id INTEGER, sku VARCHAR)"])
    dmt = make_fake_dmt(tmp_path)
    monkeypatch.setenv("FACTPULL_DMT", str(dmt))

    rc = build_task.main(["build", "--workspace", str(ws)])
    captured = capsys.readouterr()

    assert rc == 0, captured.err
    err_lines = captured.err.splitlines()
    assert (
        "factpull: replaced 1 character(s) that are not valid text in sources/items.json, "
        "first at pointer /0/sku"
    ) in err_lines, captured.err
    assert read_rows(db, "items") == [(1, "A1\ufffd"), (2, "B2")]


def test_invalid_bytes_in_slack_export_are_replaced_and_reported(tmp_path, monkeypatch, capsys):
    ws, db = make_workspace(tmp_path, provider_none=True)
    zpath = ws / "sources" / "chat.zip"
    with zipfile.ZipFile(str(zpath), "w") as z:
        z.writestr("channels.json", json.dumps([{"id": "C1", "name": "general"}]))
        z.writestr(
            "general/2023-11-14.json",
            b'[{"type": "message", "user": "U1", "ts": "1700000000.000100", '
            b'"text": "Caf\xc3\xa9 ship \xff Friday"}]',
        )
    dmt = make_fake_dmt(tmp_path)
    monkeypatch.setenv("FACTPULL_DMT", str(dmt))

    build_task.main(["build", "--workspace", str(ws)])
    captured = capsys.readouterr()

    out_lines = captured.out.splitlines()
    assert (
        "Read 1 conversation(s) with 1 message(s) from 1 source(s); 0 fact(s) kept, 0 rejected"
    ) in out_lines, captured.out + "\n---\n" + captured.err
    err_lines = captured.err.splitlines()
    assert (
        "factpull: replaced 1 character(s) that are not valid text in sources/chat.zip, "
        "first at general/2023-11-14.json message 1"
    ) in err_lines, captured.err
    assert not any(line.startswith("factpull: skipped") for line in err_lines), captured.err


def test_non_utf8_tables_are_decoded_and_reported_without_replacement(tmp_path, monkeypatch, capsys):
    ws, db = make_workspace(tmp_path)
    (ws / "sources" / "t.csv").write_bytes(b"id,city\n1,Montr\xe9al\n")
    (ws / "sources" / "u.csv").write_bytes(
        b"\xff\xfe" + "id,city\n2,Qu\u00e9bec\n".encode("utf-16-le")
    )
    make_template(
        tmp_path,
        [
            "CREATE TABLE main.t (id INTEGER, city VARCHAR)",
            "CREATE TABLE main.u (id INTEGER, city VARCHAR)",
        ],
    )
    dmt = make_fake_dmt(tmp_path)
    monkeypatch.setenv("FACTPULL_DMT", str(dmt))

    build_task.main(["build", "--workspace", str(ws)])
    captured = capsys.readouterr()

    err_lines = captured.err.splitlines()
    first = "factpull: read sources/t.csv as cp1252"
    second = "factpull: read sources/u.csv as utf-16-le"
    assert first in err_lines, captured.err
    assert second in err_lines, captured.err
    assert err_lines.index(first) < err_lines.index(second), captured.err
    assert not any(line.startswith("factpull: replaced") for line in err_lines), captured.err
    assert read_rows(db, "t") == [(1, "Montr\u00e9al")]
    assert read_rows(db, "u") == [(2, "Qu\u00e9bec")]