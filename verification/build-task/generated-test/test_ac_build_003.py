# hotdocs-criterion: sha256:ad93761e3d15d965fbdc98ec60743ead57403c79166c4d4cb496a891b1cdcaa2
import os
import stat
import sys

import build_task


def make_fake_dmt(tmp_path, compile_fails):
    log_path = tmp_path / "dmt.log"
    template = tmp_path / "template.duckdb"
    script = tmp_path / "fake_dmt"
    src = ""
    src += "#!" + sys.executable + "\n"
    src += "import os\n"
    src += "import shutil\n"
    src += "import sys\n"
    src += "arg = sys.argv[1] if len(sys.argv) > 1 else ''\n"
    src += "with open(" + repr(str(log_path)) + ", 'a', encoding='utf-8') as f:\n"
    src += "    f.write(arg + '\\n')\n"
    src += "if arg == 'apply':\n"
    src += "    template = " + repr(str(template)) + "\n"
    src += "    if os.path.exists(template) and os.path.exists('profiles.yml'):\n"
    src += "        target = None\n"
    src += "        with open('profiles.yml', encoding='utf-8') as pf:\n"
    src += "            for line in pf:\n"
    src += "                s = line.strip()\n"
    src += "                if s.startswith('path:'):\n"
    src += "                    target = s[len('path:'):].strip().strip(\"'\").strip('\"')\n"
    src += "                    break\n"
    src += "        if target:\n"
    src += "            shutil.copyfile(template, target)\n"
    if compile_fails:
        src += "if arg == 'compile':\n"
        src += "    print('models/factpull.yml:3: error E104: bad thing')\n"
        src += "    sys.exit(1)\n"
    src += "if arg == 'test':\n"
    src += "    print('Tests: 1 passed, 0 failed, 0 errored')\n"
    src += "sys.exit(0)\n"
    script.write_text(src, encoding="utf-8")
    script.chmod(script.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return script, log_path


def make_workspace(tmp_path, files):
    w = tmp_path / "w"
    (w / "sources").mkdir(parents=True)
    toml = ""
    toml += "[model]\n"
    toml += "provider = " + repr("none") + "\n"
    toml += "\n[output]\n"
    toml += "duckdb_path = " + repr(str(tmp_path / "factpull.duckdb")) + "\n"
    (w / "factpull.toml").write_text(toml, encoding="utf-8")
    for name, text in files.items():
        (w / "sources" / name).write_text(text, encoding="utf-8")
    return str(w)


def test_dmt_compile_failure_reports_diagnostics(tmp_path, monkeypatch, capsys):
    w = make_workspace(tmp_path, {"t.csv": "id\n1\n"})
    script, log_path = make_fake_dmt(tmp_path, compile_fails=True)
    monkeypatch.setenv("FACTPULL_DMT", str(script))

    rc = build_task.main(["build", "--workspace", w])
    out, err = capsys.readouterr()

    assert rc == 1
    assert "factpull: dmt compile failed (exit 1)" in err
    assert "  models/factpull.yml:3: error E104: bad thing" in err
    log_lines = [l for l in log_path.read_text(encoding="utf-8").splitlines() if l != ""]
    assert log_lines == ["compile"]
    lines = out.splitlines()
    assert len(lines) >= 2
    assert lines[0] == "Read 1 table(s) from 1 source(s); skipped 0 source(s) of other kinds"
    assert lines[1].startswith("Model: 1 entities, 0 relationships -> ")


def test_no_table_or_conversation_sources(tmp_path, monkeypatch, capsys):
    w = make_workspace(tmp_path, {"memo.md": "# Memo\n\nSome notes.\n"})
    script, _log_path = make_fake_dmt(tmp_path, compile_fails=False)
    monkeypatch.setenv("FACTPULL_DMT", str(script))

    rc = build_task.main(["build", "--workspace", w])
    _out, err = capsys.readouterr()

    assert rc == 1
    assert "factpull: no table or conversation sources found" in err


def test_dmt_not_found_returns_3(tmp_path, monkeypatch, capsys):
    w = make_workspace(tmp_path, {"t.csv": "id\n1\n"})
    monkeypatch.setenv("FACTPULL_DMT", "/no/such/dmt")

    rc = build_task.main(["build", "--workspace", w])
    _out, err = capsys.readouterr()

    assert rc == 3
    assert err.startswith("factpull: ")