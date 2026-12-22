# hotdocs-criterion: sha256:fe5e0cad6954916d255a190683a6ff63dea58c6197e56fee853d436dd4b188d0
import json
import os
import stat
import sys

import build_task


def write_fake_dmt(tmp_path, log_path, compile_fails):
    template = str(tmp_path / "template.duckdb")
    script = tmp_path / "fake_dmt.py"
    src = "#!" + sys.executable + "\n"
    src += "import os, shutil, sys\n"
    src += "LOG = " + repr(str(log_path)) + "\n"
    src += "TEMPLATE = " + repr(template) + "\n"
    src += "COMPILE_FAILS = " + repr(bool(compile_fails)) + "\n"
    src += "arg = sys.argv[1] if len(sys.argv) > 1 else ''\n"
    src += "with open(LOG, 'a', encoding='utf-8') as f:\n"
    src += "    f.write(arg + '\\n')\n"
    src += "if arg == 'compile' and COMPILE_FAILS:\n"
    src += "    print(" + repr("models/factpull.yml:3: error E104: bad thing") + ")\n"
    src += "    sys.exit(1)\n"
    src += "if arg == 'apply' and os.path.exists(TEMPLATE):\n"
    src += "    target = None\n"
    src += "    if os.path.exists('profiles.yml'):\n"
    src += "        with open('profiles.yml', encoding='utf-8') as f:\n"
    src += "            for line in f:\n"
    src += "                s = line.strip()\n"
    src += "                if s.startswith('path:'):\n"
    src += "                    v = s[len('path:'):].strip()\n"
    src += "                    if len(v) >= 2 and v[0] == v[-1] and v[0] in '\\'\"':\n"
    src += "                        v = v[1:-1]\n"
    src += "                    target = v\n"
    src += "    if target:\n"
    src += "        shutil.copyfile(TEMPLATE, target)\n"
    src += "if arg == 'test':\n"
    src += "    print(" + repr("Tests: 1 passed, 0 failed, 0 errored") + ")\n"
    src += "sys.exit(0)\n"
    script.write_text(src, encoding="utf-8")
    script.chmod(script.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return str(script)


def make_workspace(tmp_path, files):
    ws = tmp_path / "ws"
    sources = ws / "sources"
    sources.mkdir(parents=True)
    db_path = str(tmp_path / "factpull.duckdb")
    toml = "[model]\n"
    toml += "provider = \"none\"\n\n"
    toml += "[output]\n"
    toml += "duckdb_path = " + json.dumps(db_path) + "\n"
    (ws / "factpull.toml").write_text(toml, encoding="utf-8")
    for name, text in files.items():
        (sources / name).write_text(text, encoding="utf-8")
    return str(ws)


def read_log(log_path):
    if not os.path.exists(log_path):
        return []
    with open(log_path, encoding="utf-8") as f:
        return [line.rstrip("\n") for line in f if line.strip()]


def test_compile_failure_stops_build_and_prints_diagnostic(tmp_path, monkeypatch, capsys):
    log_path = tmp_path / "dmt.log"
    dmt = write_fake_dmt(tmp_path, log_path, compile_fails=True)
    monkeypatch.setenv("FACTPULL_DMT", dmt)
    w = make_workspace(tmp_path, {"t.csv": "id\n1\n"})

    rc = build_task.main(["build", "--workspace", w])
    out, err = capsys.readouterr()

    assert rc == 1, (out, err)
    assert "factpull: dmt compile failed (exit 1)" in err
    assert "  models/factpull.yml:3: error E104: bad thing" in err
    assert read_log(str(log_path)) == ["compile"]
    lines = out.splitlines()
    assert len(lines) >= 2, out
    assert lines[0] == "Read 1 table(s) from 1 source(s); skipped 0 source(s) of other kinds"
    assert lines[1].startswith("Model: 1 entities, 0 relationships -> ")


def test_no_table_or_conversation_sources(tmp_path, monkeypatch, capsys):
    log_path = tmp_path / "dmt.log"
    dmt = write_fake_dmt(tmp_path, log_path, compile_fails=False)
    monkeypatch.setenv("FACTPULL_DMT", dmt)
    w = make_workspace(tmp_path, {"memo.md": "# Memo\n\nNothing tabular here.\n"})

    rc = build_task.main(["build", "--workspace", w])
    out, err = capsys.readouterr()

    assert rc == 1, (out, err)
    assert "factpull: no table or conversation sources found" in err


def test_dmt_not_found_returns_3(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("FACTPULL_DMT", "/no/such/dmt")
    w = make_workspace(tmp_path, {"t.csv": "id\n1\n"})

    rc = build_task.main(["build", "--workspace", w])
    out, err = capsys.readouterr()

    assert rc == 3, (out, err)
    assert err.startswith("factpull: "), err