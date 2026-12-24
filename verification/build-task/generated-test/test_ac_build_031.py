# hotdocs-criterion: sha256:2ed53b536f3868df1c5dc9e9cc579b9eec16e40c0c48dd377d3c7e414fe16d76
import io
import os
import stat
import sys
import zipfile

import duckdb

import build_task


def make_fake_dmt(tmp_path):
    log_path = tmp_path / "dmt.log"
    template = tmp_path / "template.duckdb"
    script = tmp_path / "fake_dmt.py"
    source = (
        "#!" + sys.executable + "\n"
        "import os\n"
        "import shutil\n"
        "import sys\n"
        "log = " + repr(str(log_path)) + "\n"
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
        "                path = s[len('path:'):].strip()\n"
        "                if len(path) >= 2 and path[0] == path[-1] and path[0] in ('\"', \"'\"):\n"
        "                    path = path[1:-1]\n"
        "                break\n"
        "    if path:\n"
        "        shutil.copyfile(template, path)\n"
        "if cmd == 'test':\n"
        "    print('Tests: 1 passed, 0 failed, 0 errored')\n"
        "sys.exit(0)\n"
    )
    script.write_text(source, encoding="utf-8")
    script.chmod(script.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return script


def make_workspace(tmp_path, provider=None):
    w = tmp_path / "ws"
    (w / "sources").mkdir(parents=True)
    duckdb_path = tmp_path / "factpull.duckdb"
    text = '[sources]\npaths = ["sources"]\n\n'
    if provider is not None:
        text += "[model]\nprovider = " + repr(provider) + "\n\n"
    text += "[output]\nduckdb_path = " + repr(str(duckdb_path)) + "\n"
    (w / "factpull.toml").write_text(text, encoding="utf-8")
    return w, duckdb_path


def make_template(tmp_path, statements):
    con = duckdb.connect(str(tmp_path / "template.duckdb"))
    try:
        for s in statements:
            con.execute(s)
    finally:
        con.close()


def read_rows(duckdb_path, table):
    con = duckdb.connect(str(duckdb_path), read_only=True)
    try:
        return con.execute("SELECT * FROM main." + table + " ORDER BY 1").fetchall()
    finally:
        con.close()


def test_lone_surrogate_in_json_is_replaced_and_loaded(tmp_path, monkeypatch, capsys):
    w, duckdb_path = make_workspace(tmp_path)
    dmt = make_fake_dmt(tmp_path)
    monkeypatch.setenv("FACTPULL_DMT", str(dmt))
    json_text = '[{"id": 1, "sku": "A1\\ud83d"}, {"id": 2, "sku": "B2"}]'
    assert "\\ud83d" in json_text
    (w / "sources" / "items.json").write_bytes(json_text.encode("ascii"))
    make_template(tmp_path, ["CREATE TABLE main.items (id INTEGER, sku VARCHAR)"])

    rc = build_task.main(["build", "--workspace", str(w)])
    out, err = capsys.readouterr()

    assert rc == 0, out + "\n" + err
    assert (
        "factpull: replaced 1 character(s) that are not valid text in sources/items.json, "
        "first at pointer /0/sku"
    ) in err.splitlines(), err
    rows = read_rows(duckdb_path, "items")
    assert sorted(rows) == [(1, "A1\ufffd"), (2, "B2")]


def test_invalid_byte_in_slack_export_is_replaced_not_skipped(tmp_path, monkeypatch, capsys):
    w, duckdb_path = make_workspace(tmp_path, provider="none")
    dmt = make_fake_dmt(tmp_path)
    monkeypatch.setenv("FACTPULL_DMT", str(dmt))
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("channels.json", b'[{"id": "C1", "name": "general"}]')
        z.writestr(
            "general/2023-11-14.json",
            b'[{"type": "message", "user": "U1", "ts": "1700000000.000100", '
            b'"text": "Caf\xc3\xa9 ship \xff Friday"}]',
        )
    (w / "sources" / "chat.zip").write_bytes(buf.getvalue())

    build_task.main(["build", "--workspace", str(w)])
    out, err = capsys.readouterr()

    assert (
        "Read 1 conversation(s) with 1 message(s) from 1 source(s); 0 fact(s) kept, 0 rejected"
    ) in out.splitlines(), out + "\n" + err
    err_lines = err.splitlines()
    assert (
        "factpull: replaced 1 character(s) that are not valid text in sources/chat.zip, "
        "first at general/2023-11-14.json message 1"
    ) in err_lines, err
    assert not [l for l in err_lines if l.startswith("factpull: skipped")], err


def test_cp1252_and_utf16_csv_are_decoded(tmp_path, monkeypatch, capsys):
    w, duckdb_path = make_workspace(tmp_path)
    dmt = make_fake_dmt(tmp_path)
    monkeypatch.setenv("FACTPULL_DMT", str(dmt))
    (w / "sources" / "t.csv").write_bytes(b"id,city\n1,Montr\xe9al\n")
    (w / "sources" / "u.csv").write_bytes(
        b"\xff\xfe" + "id,city\n2,Qu\u00e9bec\n".encode("utf-16-le")
    )
    make_template(
        tmp_path,
        [
            "CREATE TABLE main.t (id INTEGER, city VARCHAR)",
            "CREATE TABLE main.u (id INTEGER, city VARCHAR)",
        ],
    )

    build_task.main(["build", "--workspace", str(w)])
    out, err = capsys.readouterr()

    err_lines = err.splitlines()
    t_line = "factpull: read sources/t.csv as cp1252"
    u_line = "factpull: read sources/u.csv as utf-16-le"
    assert t_line in err_lines, err
    assert u_line in err_lines, err
    assert err_lines.index(t_line) < err_lines.index(u_line), err
    assert not [l for l in err_lines if l.startswith("factpull: replaced")], err
    assert read_rows(duckdb_path, "t") == [(1, "Montr\u00e9al")]
    assert read_rows(duckdb_path, "u") == [(2, "Qu\u00e9bec")]