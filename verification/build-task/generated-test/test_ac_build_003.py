# hotdocs-criterion: sha256:62fde933b1c634b64450f0dc7655e8281ce2194edfb504fc130bb9eef2a6c3ab
import json
import os
import stat
import sys

import build_task


DIAG = "models/factpull.yml:3: error E104: bad thing"


def make_workspace(tmp_path, files):
    w = tmp_path / "ws"
    w.mkdir()
    toml = (
        "[model]\n"
        + "provider = " + json.dumps("none") + "\n"
        + "\n"
        + "[output]\n"
        + "duckdb_path = " + json.dumps(str(tmp_path / "factpull.duckdb")) + "\n"
    )
    (w / "factpull.toml").write_text(toml, encoding="utf-8")
    src = w / "sources"
    src.mkdir()
    for name, text in files.items():
        (src / name).write_text(text, encoding="utf-8")
    return w


def make_fake_dmt(tmp_path, fail_compile=False):
    log = tmp_path / "dmt.log"
    template = tmp_path / "template.duckdb"
    script = tmp_path / "fake_dmt"
    src = (
        "#!" + sys.executable + "\n"
        + "import os\n"
        + "import shutil\n"
        + "import sys\n"
        + "LOG = " + repr(str(log)) + "\n"
        + "TEMPLATE = " + repr(str(template)) + "\n"
        + "FAIL_COMPILE = " + repr(bool(fail_compile)) + "\n"
        + "DIAG = " + repr(DIAG) + "\n"
        + "arg = sys.argv[1] if len(sys.argv) > 1 else ''\n"
        + "with open(LOG, 'a', encoding='utf-8') as f:\n"
        + "    f.write(arg + '\\n')\n"
        + "if arg == 'apply' and os.path.exists(TEMPLATE):\n"
        + "    target = None\n"
        + "    if os.path.exists('profiles.yml'):\n"
        + "        with open('profiles.yml', encoding='utf-8') as f:\n"
        + "            for line in f:\n"
        + "                s = line.strip()\n"
        + "                if s.startswith('path:'):\n"
        + "                    target = s[len('path:'):].strip().strip(chr(39)).strip(chr(34))\n"
        + "                    break\n"
        + "    if target:\n"
        + "        shutil.copyfile(TEMPLATE, target)\n"
        + "if arg == 'compile' and FAIL_COMPILE:\n"
        + "    print(DIAG)\n"
        + "    sys.exit(1)\n"
        + "if arg == 'test':\n"
        + "    print('Tests: 1 passed, 0 failed, 0 errored')\n"
        + "sys.exit(0)\n"
    )
    script.write_text(src, encoding="utf-8")
    os.chmod(script, os.stat(script).st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return script, log


def test_failing_compile_stops_build_and_reports(tmp_path, monkeypatch, capsys):
    w = make_workspace(tmp_path, {"t.csv": "id\n1\n"})
    script, log = make_fake_dmt(tmp_path, fail_compile=True)
    monkeypatch.setenv(build_task.DMT_ENV, str(script))
    monkeypatch.setenv("FACTPULL_DMT", str(script))

    rc = build_task.main(["build", "--workspace", str(w)])
    captured = capsys.readouterr()

    assert rc == 1
    assert "factpull: dmt compile failed (exit 1)" in captured.err
    assert "  " + DIAG in captured.err
    assert log.read_text(encoding="utf-8").splitlines() == ["compile"]
    lines = captured.out.splitlines()
    assert len(lines) >= 2
    assert lines[0] == "Read 1 table(s) from 1 source(s); skipped 0 source(s) of other kinds"
    assert lines[1].startswith("Model: 1 entities, 0 relationships -> ")


def test_no_table_or_conversation_sources(tmp_path, monkeypatch, capsys):
    w = make_workspace(tmp_path, {"memo.md": "# Memo\n\nSome text.\n"})
    script, log = make_fake_dmt(tmp_path)
    monkeypatch.setenv("FACTPULL_DMT", str(script))

    rc = build_task.main(["build", "--workspace", str(w)])
    captured = capsys.readouterr()

    assert rc == 1
    assert "factpull: no table or conversation sources found" in captured.err


def test_dmt_not_found_returns_3(tmp_path, monkeypatch, capsys):
    w = make_workspace(tmp_path, {"t.csv": "id\n1\n"})
    monkeypatch.setenv("FACTPULL_DMT", "/no/such/dmt")

    rc = build_task.main(["build", "--workspace", str(w)])
    captured = capsys.readouterr()

    assert rc == 3
    assert captured.err.startswith("factpull: ")