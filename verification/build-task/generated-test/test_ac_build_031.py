# hotdocs-criterion: sha256:82c6d2843d65649c8f95e39e6ff13985a6a8ba249b918820ab1540f2611b19f0
import os
import stat
import sys
import zipfile

import duckdb

import build_task


def make_fake_dmt(tmp_path):
    log_path = tmp_path / "dmt.log"
    template = tmp_path / "template.duckdb"
    script = tmp_path / "fake_dmt"
    lines = [
        "#!" + sys.executable,
        "import os",
        "import shutil",
        "import sys",
        "LOG = " + repr(str(log_path)),
        "TEMPLATE = " + repr(str(template)),
        "arg = sys.argv[1] if len(sys.argv) > 1 else ''",
        "with open(LOG, 'a', encoding='utf-8') as f:",
        "    f.write(arg + '\\n')",
        "if arg == 'apply' and os.path.exists(TEMPLATE):",
        "    path = None",
        "    with open('profiles.yml', encoding='utf-8') as f:",
        "        for line in f:",
        "            s = line.strip()",
        "            if s.startswith('path:'):",
        "                v = s[5:].strip()",
        "                if len(v) >= 2 and v[0] == v[-1] == \"'\":",
        "                    v = v[1:-1].replace(\"''\", \"'\")",
        "                elif len(v) >= 2 and v[0] == v[-1] == '\"':",
        "                    v = v[1:-1]",
        "                path = v",
        "                break",
        "    if path:",
        "        shutil.copyfile(TEMPLATE, path)",
        "if arg == 'test':",
        "    print('Tests: 1 passed, 0 failed, 0 errored')",
        "sys.exit(0)",
        "",
    ]
    script.write_text("\n".join(lines), encoding="utf-8")
    script.chmod(script.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return script


def make_workspace(tmp_path, provider_none=False):
    w = tmp_path / "w"
    (w / "sources").mkdir(parents=True)
    db = tmp_path / "out.duckdb"
    text = "[sources]\npaths = [\"sources\"]\n\n"
    if provider_none:
        text += "[model]\nprovider = \"none\"\n\n"
    text += "[output]\nduckdb_path = " + repr(str(db)) + "\n"
    (w / "factpull.toml").write_text(text, encoding="utf-8")
    return w, db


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
        return con.execute("SELECT * FROM " + table + " ORDER BY 1").fetchall()
    finally:
        con.close()


def test_lone_surrogate_in_json_is_replaced_and_reported(tmp_path, monkeypatch, capsys):
    w, db = make_workspace(tmp_path)
    (w / "sources" / "items.json").write_bytes(
        b'[{"id": 1, "sku": "A1\\ud83d"}, {"id": 2, "sku": "B2"}]'
    )
    dmt = make_fake_dmt(tmp_path)
    monkeypatch.setenv("FACTPULL_DMT", str(dmt))
    make_template(tmp_path, ["CREATE TABLE main.items (id INTEGER, sku VARCHAR)"])

    code = build_task.main(["build", "--workspace", str(w)])
    out, err = capsys.readouterr()

    assert code == 0, out + "\n" + err
    assert (
        "factpull: replaced 1 character(s) that are not valid text in sources/items.json, first at pointer /0/sku"
        in err.splitlines()
    ), err
    rows = read_rows(db, "main.items")
    assert sorted(rows) == [(1, "A1\ufffd"), (2, "B2")]


def test_invalid_utf8_in_slack_export_is_replaced_and_reported(tmp_path, monkeypatch, capsys):
    w, db = make_workspace(tmp_path, provider_none=True)
    zpath = w / "sources" / "chat.zip"
    with zipfile.ZipFile(str(zpath), "w") as z:
        z.writestr("channels.json", b'[{"id": "C1", "name": "general"}]')
        z.writestr(
            "general/2023-11-14.json",
            b'[{"type": "message", "user": "U1", "ts": "1700000000.000100", '
            b'"text": "Caf\xc3\xa9 ship \xff Friday"}]',
        )
    dmt = make_fake_dmt(tmp_path)
    monkeypatch.setenv("FACTPULL_DMT", str(dmt))

    build_task.main(["build", "--workspace", str(w)])
    out, err = capsys.readouterr()

    assert (
        "Read 1 conversation(s) with 1 message(s) from 1 source(s); 0 fact(s) kept, 0 rejected"
        in out.splitlines()
    ), out + "\n" + err
    assert (
        "factpull: replaced 1 character(s) that are not valid text in sources/chat.zip, first at general/2023-11-14.json message 1"
        in err.splitlines()
    ), err
    assert not any(line.startswith("factpull: skipped") for line in err.splitlines()), err


def test_non_utf8_encodings_are_read_and_reported(tmp_path, monkeypatch, capsys):
    w, db = make_workspace(tmp_path)
    (w / "sources" / "t.csv").write_bytes(b"id,city\n1,Montr\xe9al\n")
    (w / "sources" / "u.csv").write_bytes(b"\xff\xfe" + "id,city\n2,Qu\u00e9bec\n".encode("utf-16-le"))
    dmt = make_fake_dmt(tmp_path)
    monkeypatch.setenv("FACTPULL_DMT", str(dmt))
    make_template(
        tmp_path,
        [
            "CREATE TABLE main.t (id INTEGER, city VARCHAR)",
            "CREATE TABLE main.u (id INTEGER, city VARCHAR)",
        ],
    )

    build_task.main(["build", "--workspace", str(w)])
    out, err = capsys.readouterr()
    lines = err.splitlines()

    a = "factpull: read sources/t.csv as cp1252"
    b = "factpull: read sources/u.csv as utf-16-le"
    assert a in lines, err
    assert b in lines, err
    assert lines.index(a) < lines.index(b), err
    assert not any(line.startswith("factpull: replaced") for line in lines), err

    assert read_rows(db, "main.t") == [(1, "Montr\u00e9al")]
    assert read_rows(db, "main.u") == [(2, "Qu\u00e9bec")]