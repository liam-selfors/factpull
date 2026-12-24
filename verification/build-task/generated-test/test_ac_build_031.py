# hotdocs-criterion: sha256:f2fd0d31e56d642d40ad9204d48d7193b7949481daac0e86babee31f4b3e7515
import json
import os
import stat
import sys
import zipfile
from pathlib import Path

import build_task


def _tool_root():
    for p in Path(build_task.__file__).resolve().parents:
        if p.name == "gen":
            return str(p.parent)
    return "."


def _write_fake_dmt(tmp_path):
    log = str(tmp_path / "dmt.log")
    template = str(tmp_path / "template.duckdb")
    lines = [
        "#!" + sys.executable,
        "import os",
        "import shutil",
        "import sys",
        "LOG = " + repr(log),
        "TEMPLATE = " + repr(template),
        "arg = sys.argv[1] if len(sys.argv) > 1 else ''",
        "with open(LOG, 'a') as f:",
        "    f.write(arg + '\\n')",
        "if arg == 'apply' and os.path.exists(TEMPLATE):",
        "    path = None",
        "    with open('profiles.yml', encoding='utf-8') as f:",
        "        for line in f:",
        "            s = line.strip()",
        "            if s.startswith('path:'):",
        "                v = s[len('path:'):].strip()",
        "                if len(v) >= 2 and v[0] == \"'\" and v[-1] == \"'\":",
        "                    v = v[1:-1].replace(\"''\", \"'\")",
        "                elif len(v) >= 2 and v[0] == '\"' and v[-1] == '\"':",
        "                    v = v[1:-1]",
        "                path = v",
        "                break",
        "    if path:",
        "        shutil.copyfile(TEMPLATE, path)",
        "if arg == 'test':",
        "    print('Tests: 1 passed, 0 failed, 0 errored')",
        "sys.exit(0)",
    ]
    script = tmp_path / "fake_dmt"
    script.write_text("\n".join(lines) + "\n", encoding="utf-8")
    os.chmod(str(script), os.stat(str(script)).st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return str(script)


def _make_workspace(tmp_path, extra_toml=""):
    w = tmp_path / "w"
    (w / "sources").mkdir(parents=True)
    duckdb_path = str(tmp_path / "out.duckdb")
    toml = (
        "[sources]\n"
        "paths = [\"sources\"]\n"
        "\n"
        + extra_toml
        + "[output]\n"
        "duckdb_path = " + json.dumps(duckdb_path) + "\n"
    )
    (w / "factpull.toml").write_text(toml, encoding="utf-8")
    return w, duckdb_path


def test_lone_surrogate_in_tree_source_is_replaced_and_reported(tmp_path, monkeypatch, capfd):
    import duckdb

    w, duckdb_path = _make_workspace(tmp_path)
    text = '[{"id": 1, "sku": "A1\\ud83d"}, {"id": 2, "sku": "B2"}]'
    (w / "sources" / "items.json").write_bytes(text.encode("ascii"))

    con = duckdb.connect(str(tmp_path / "template.duckdb"))
    con.execute("CREATE TABLE main.items (id INTEGER, sku VARCHAR)")
    con.execute("CHECKPOINT")
    con.close()

    dmt = _write_fake_dmt(tmp_path)
    monkeypatch.setenv("FACTPULL_DMT", dmt)

    capfd.readouterr()
    rc = build_task.main(["build", "--workspace", str(w)], repo_root=_tool_root())
    out, err = capfd.readouterr()

    assert rc == 0, "stdout:\n" + out + "\nstderr:\n" + err
    expected = ("factpull: replaced 1 character(s) that are not valid text in "
                "sources/items.json, first at pointer /0/sku")
    assert expected in err.splitlines(), err

    con = duckdb.connect(duckdb_path, read_only=True)
    try:
        rows = con.execute("SELECT id, sku FROM main.items ORDER BY id").fetchall()
    finally:
        con.close()
    assert rows == [(1, "A1\ufffd"), (2, "B2")]


def test_invalid_byte_in_chat_source_is_replaced_and_reported(tmp_path, monkeypatch, capfd):
    w, duckdb_path = _make_workspace(tmp_path, extra_toml="[model]\nprovider = \"none\"\n\n")

    zpath = w / "sources" / "chat.zip"
    msg = (b'[{"type": "message", "user": "U1", "ts": "1700000000.000100", '
           b'"text": "Ship \xff Friday"}]')
    with zipfile.ZipFile(str(zpath), "w") as zf:
        zf.writestr("channels.json", json.dumps([{"id": "C1", "name": "general"}]))
        zf.writestr("general/2023-11-14.json", msg)

    dmt = _write_fake_dmt(tmp_path)
    monkeypatch.setenv("FACTPULL_DMT", dmt)

    capfd.readouterr()
    build_task.main(["build", "--workspace", str(w)], repo_root=_tool_root())
    out, err = capfd.readouterr()

    assert ("Read 1 conversation(s) with 1 message(s) from 1 source(s); "
            "0 fact(s) kept, 0 rejected") in out.splitlines(), "stdout:\n" + out + "\nstderr:\n" + err
    expected = ("factpull: replaced 1 character(s) that are not valid text in "
                "sources/chat.zip, first at general/2023-11-14.json message 1")
    assert expected in err.splitlines(), err
    assert not any(line.startswith("factpull: skipped") for line in err.splitlines()), err