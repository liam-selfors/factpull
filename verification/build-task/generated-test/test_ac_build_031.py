# hotdocs-criterion: sha256:1e5f5d86330fe84530d51e5ce65d9cab514bf8287a72afdfe129a292107bcd45
import json
import os
import stat
import sys
import zipfile

import duckdb

import build_task


def write_fake_dmt(tmp_path):
    log = str(tmp_path / "dmt.log")
    template = str(tmp_path / "template.duckdb")
    script = tmp_path / "fake_dmt.py"
    src = (
        "#!" + sys.executable + "\n"
        "import os\n"
        "import shutil\n"
        "import sys\n"
        "LOG = " + repr(log) + "\n"
        "TEMPLATE = " + repr(template) + "\n"
        "cmd = sys.argv[1] if len(sys.argv) > 1 else ''\n"
        "with open(LOG, 'a', encoding='utf-8') as f:\n"
        "    f.write(cmd + '\\n')\n"
        "if cmd == 'apply' and os.path.exists(TEMPLATE):\n"
        "    path = None\n"
        "    with open('profiles.yml', encoding='utf-8') as f:\n"
        "        for line in f:\n"
        "            s = line.strip()\n"
        "            if s.startswith('path:'):\n"
        "                path = s[len('path:'):].strip().strip(" + repr("'\"") + ")\n"
        "    if path:\n"
        "        shutil.copyfile(TEMPLATE, path)\n"
        "if cmd == 'test':\n"
        "    print('Tests: 1 passed, 0 failed, 0 errored')\n"
        "sys.exit(0)\n"
    )
    script.write_text(src, encoding="utf-8")
    script.chmod(script.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return str(script), log


def make_workspace(tmp_path, extra_toml=""):
    w = tmp_path / "ws"
    (w / "sources").mkdir(parents=True)
    duckdb_path = str(tmp_path / "factpull.duckdb")
    toml = (
        extra_toml
        + "[sources]\n"
        + "paths = [\"sources\"]\n"
        + "\n"
        + "[output]\n"
        + "duckdb_path = " + json.dumps(duckdb_path) + "\n"
    )
    (w / "factpull.toml").write_text(toml, encoding="utf-8")
    return w, duckdb_path


def test_invalid_text_in_tree_source_is_replaced_and_loaded(tmp_path, monkeypatch, capsys):
    w, duckdb_path = make_workspace(tmp_path)
    data = b'[{"id": 1, "sku": "A1\\ud83d"}, {"id": 2, "sku": "B2"}]'
    assert b"\\ud83d" in data
    (w / "sources" / "items.json").write_bytes(data)

    template = str(tmp_path / "template.duckdb")
    con = duckdb.connect(template)
    con.execute("CREATE TABLE main.items (id INTEGER, sku VARCHAR)")
    con.close()

    dmt, log = write_fake_dmt(tmp_path)
    monkeypatch.setenv("FACTPULL_DMT", dmt)

    rc = build_task.main(["build", "--workspace", str(w)])
    out, err = capsys.readouterr()

    assert rc == 0, (out, err)
    assert (
        "factpull: replaced 1 character(s) that are not valid text in sources/items.json, "
        "first at pointer /0/sku"
    ) in err.splitlines(), err

    con = duckdb.connect(duckdb_path, read_only=True)
    try:
        rows = con.execute("SELECT id, sku FROM main.items ORDER BY id").fetchall()
    finally:
        con.close()
    assert sorted(rows) == [(1, "A1\ufffd"), (2, "B2")]


def test_invalid_text_in_chat_source_is_replaced_not_skipped(tmp_path, monkeypatch, capsys):
    w, duckdb_path = make_workspace(tmp_path, extra_toml="[model]\nprovider = \"none\"\n\n")
    day = b'[{"type": "message", "user": "U1", "ts": "1700000000.000100", "text": "Ship \xff Friday"}]'
    with zipfile.ZipFile(str(w / "sources" / "chat.zip"), "w") as z:
        z.writestr("channels.json", json.dumps([{"id": "C1", "name": "general"}]))
        z.writestr("general/2023-11-14.json", day)

    dmt, log = write_fake_dmt(tmp_path)
    monkeypatch.setenv("FACTPULL_DMT", dmt)

    build_task.main(["build", "--workspace", str(w)])
    out, err = capsys.readouterr()

    assert (
        "Read 1 conversation(s) with 1 message(s) from 1 source(s); 0 fact(s) kept, 0 rejected"
    ) in out.splitlines(), (out, err)
    assert (
        "factpull: replaced 1 character(s) that are not valid text in sources/chat.zip, "
        "first at general/2023-11-14.json message 1"
    ) in err.splitlines(), err
    assert not any(line.startswith("factpull: skipped") for line in err.splitlines()), err