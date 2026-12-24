# hotdocs-criterion: sha256:503fbc69d13d260818f9e28a2775416ac2a0d2cf021d55cca8cc069ab841d3e4
import json
import os
import stat
import sys

import build_task


def make_workspace(tmp_path, files):
    w = tmp_path / "w"
    src = w / "sources"
    src.mkdir(parents=True)
    for name, text in files.items():
        (src / name).write_text(text, encoding="utf-8")
    toml = (
        "[sources]\n"
        + "paths = [\"sources\"]\n"
        + "\n"
        + "[model]\n"
        + "provider = \"none\"\n"
        + "\n"
        + "[output]\n"
        + "duckdb_path = " + json.dumps(str(tmp_path / "out.duckdb")) + "\n"
    )
    (w / "factpull.toml").write_text(toml, encoding="utf-8")
    return str(w)


def make_fake_dmt(tmp_path, compile_fails):
    log = tmp_path / "dmt.log"
    template = tmp_path / "template.duckdb"
    script = tmp_path / "fake_dmt"
    body = (
        "#!" + sys.executable + "\n"
        + "import os\n"
        + "import shutil\n"
        + "import sys\n"
        + "LOG = " + repr(str(log)) + "\n"
        + "TEMPLATE = " + repr(str(template)) + "\n"
        + "COMPILE_FAILS = " + repr(bool(compile_fails)) + "\n"
        + "arg = sys.argv[1] if len(sys.argv) > 1 else ''\n"
        + "with open(LOG, 'a', encoding='utf-8') as f:\n"
        + "    f.write(arg + '\\n')\n"
        + "if arg == 'compile' and COMPILE_FAILS:\n"
        + "    print('models/factpull.yml:3: error E104: bad thing')\n"
        + "    sys.exit(1)\n"
        + "if arg == 'apply' and os.path.exists(TEMPLATE):\n"
        + "    target = None\n"
        + "    if os.path.exists('profiles.yml'):\n"
        + "        with open('profiles.yml', encoding='utf-8') as f:\n"
        + "            for line in f:\n"
        + "                s = line.strip()\n"
        + "                if s.startswith('path:'):\n"
        + "                    v = s[len('path:'):].strip()\n"
        + "                    if len(v) >= 2 and v[0] == v[-1] and v[0] in '\\'\"':\n"
        + "                        v = v[1:-1]\n"
        + "                    target = v\n"
        + "                    break\n"
        + "    if target:\n"
        + "        shutil.copyfile(TEMPLATE, target)\n"
        + "if arg == 'test':\n"
        + "    print('Tests: 1 passed, 0 failed, 0 errored')\n"
        + "sys.exit(0)\n"
    )
    script.write_text(body, encoding="utf-8")
    os.chmod(str(script), os.stat(str(script)).st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return str(script), log


def test_compile_failure_reports_diagnostics_and_stops(tmp_path, monkeypatch, capsys):
    w = make_workspace(tmp_path, {"t.csv": "id\n1\n"})
    dmt, log = make_fake_dmt(tmp_path, compile_fails=True)
    monkeypatch.setenv("FACTPULL_DMT", dmt)

    rc = build_task.main(["build", "--workspace", w])
    out, err = capsys.readouterr()

    assert rc == 1
    assert "factpull: dmt compile failed (exit 1)" in err
    assert "  models/factpull.yml:3: error E104: bad thing" in err
    assert log.read_text(encoding="utf-8").splitlines() == ["compile"]
    lines = out.splitlines()
    assert len(lines) >= 2, out
    assert lines[0] == "Read 1 table(s) from 1 source(s); skipped 0 source(s) of other kinds"
    assert lines[1].startswith("Model: 1 entities, 0 relationships -> ")


def test_no_table_or_conversation_sources(tmp_path, monkeypatch, capsys):
    w = make_workspace(tmp_path, {"memo.md": "# Memo\n\nSome notes.\n"})
    dmt, log = make_fake_dmt(tmp_path, compile_fails=False)
    monkeypatch.setenv("FACTPULL_DMT", dmt)

    rc = build_task.main(["build", "--workspace", w])
    out, err = capsys.readouterr()

    assert rc == 1
    assert "factpull: no table or conversation sources found" in err


def test_dmt_not_found_returns_3(tmp_path, monkeypatch, capsys):
    w = make_workspace(tmp_path, {"t.csv": "id\n1\n"})
    monkeypatch.setenv("FACTPULL_DMT", "/no/such/dmt")

    rc = build_task.main(["build", "--workspace", w])
    out, err = capsys.readouterr()

    assert rc == 3
    assert err.startswith("factpull: "), err