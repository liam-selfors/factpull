# hotdocs-criterion: sha256:5f4a7c4b11edc5ba0f88ea4874b7cef65caa31a21069eb30fcac8fe1c365e69a
import json
import os
import stat
import sys

import build_task


def _make_workspace(tmp_path, files):
    w = tmp_path / "ws"
    sources = w / "sources"
    sources.mkdir(parents=True)
    for name, text in files.items():
        (sources / name).write_text(text, encoding="utf-8")
    db_path = str(tmp_path / "out.duckdb")
    toml = (
        "[model]\n"
        + "provider = \"none\"\n"
        + "\n"
        + "[output]\n"
        + "duckdb_path = " + json.dumps(db_path) + "\n"
    )
    (w / "factpull.toml").write_text(toml, encoding="utf-8")
    return str(w)


def _make_fake_dmt(tmp_path, fail_compile=False):
    log_path = str(tmp_path / "dmt.log")
    template = str(tmp_path / "template.duckdb")
    script_path = tmp_path / "fake_dmt"
    src = (
        "#!" + sys.executable + "\n"
        + "import os\n"
        + "import shutil\n"
        + "import sys\n"
        + "LOG = " + repr(log_path) + "\n"
        + "TEMPLATE = " + repr(template) + "\n"
        + "FAIL_COMPILE = " + repr(bool(fail_compile)) + "\n"
        + "arg = sys.argv[1] if len(sys.argv) > 1 else ''\n"
        + "with open(LOG, 'a', encoding='utf-8') as f:\n"
        + "    f.write(arg + '\\n')\n"
        + "if arg == 'apply' and os.path.exists(TEMPLATE):\n"
        + "    target = None\n"
        + "    if os.path.exists('profiles.yml'):\n"
        + "        with open('profiles.yml', encoding='utf-8') as pf:\n"
        + "            for line in pf:\n"
        + "                s = line.strip()\n"
        + "                if s.startswith('path:'):\n"
        + "                    target = s[len('path:'):].strip().strip(\"'\").strip('\"')\n"
        + "    if target:\n"
        + "        shutil.copyfile(TEMPLATE, target)\n"
        + "if arg == 'compile' and FAIL_COMPILE:\n"
        + "    print('models/factpull.yml:3: error E104: bad thing')\n"
        + "    sys.exit(1)\n"
        + "if arg == 'test':\n"
        + "    print('Tests: 1 passed, 0 failed, 0 errored')\n"
        + "sys.exit(0)\n"
    )
    script_path.write_text(src, encoding="utf-8")
    mode = os.stat(script_path).st_mode
    os.chmod(script_path, mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return str(script_path), log_path


def test_dmt_compile_failure_prints_diagnostics_and_stops(tmp_path, monkeypatch, capsys):
    w = _make_workspace(tmp_path, {"t.csv": "id\n1\n"})
    dmt, log_path = _make_fake_dmt(tmp_path, fail_compile=True)
    monkeypatch.setenv("FACTPULL_DMT", dmt)

    rc = build_task.main(["build", "--workspace", w])
    captured = capsys.readouterr()

    assert rc == 1
    assert "factpull: dmt compile failed (exit 1)" in captured.err
    assert "  models/factpull.yml:3: error E104: bad thing" in captured.err

    with open(log_path, encoding="utf-8") as f:
        logged = [line for line in f.read().splitlines() if line != ""]
    assert logged == ["compile"]

    lines = captured.out.splitlines()
    assert len(lines) >= 2
    assert lines[0] == "Read 1 table(s) from 1 source(s); skipped 0 source(s) of other kinds"
    assert lines[1].startswith("Model: 1 entities, 0 relationships -> ")


def test_no_table_or_conversation_sources(tmp_path, monkeypatch, capsys):
    w = _make_workspace(tmp_path, {"memo.md": "# Memo\n\nSome text.\n"})
    dmt, _log = _make_fake_dmt(tmp_path)
    monkeypatch.setenv("FACTPULL_DMT", dmt)

    rc = build_task.main(["build", "--workspace", w])
    captured = capsys.readouterr()

    assert rc == 1
    assert "factpull: no table or conversation sources found" in captured.err


def test_dmt_not_found_returns_3(tmp_path, monkeypatch, capsys):
    w = _make_workspace(tmp_path, {"t.csv": "id\n1\n"})
    monkeypatch.setenv("FACTPULL_DMT", "/no/such/dmt")

    rc = build_task.main(["build", "--workspace", w])
    captured = capsys.readouterr()

    assert rc == 3
    assert captured.err.startswith("factpull: ")