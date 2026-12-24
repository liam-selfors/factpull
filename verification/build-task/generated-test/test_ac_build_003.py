# hotdocs-criterion: sha256:23f9fedd9ea54e0eb07ae5125c231b7fb3337bdaace3baffe6429c68625ef170
import json
import os
import stat
import sys

import build_task


def make_fake_dmt(tmp_path, log_path, fail_compile):
    script = tmp_path / "fake_dmt.py"
    src = "#!" + sys.executable + "\n"
    src += "import os, shutil, sys\n"
    src += "LOG = " + repr(str(log_path)) + "\n"
    src += "TEMPLATE = " + repr(str(tmp_path / "template.duckdb")) + "\n"
    src += "FAIL_COMPILE = " + repr(bool(fail_compile)) + "\n"
    src += "arg = sys.argv[1] if len(sys.argv) > 1 else ''\n"
    src += "with open(LOG, 'a', encoding='utf-8') as f:\n"
    src += "    f.write(arg + '\\n')\n"
    src += "if arg == 'compile' and FAIL_COMPILE:\n"
    src += "    print(" + repr("models/factpull.yml:3: error E104: bad thing") + ")\n"
    src += "    sys.exit(1)\n"
    src += "if arg == 'apply' and os.path.exists(TEMPLATE):\n"
    src += "    target = None\n"
    src += "    if os.path.exists('profiles.yml'):\n"
    src += "        with open('profiles.yml', encoding='utf-8') as f:\n"
    src += "            for line in f:\n"
    src += "                s = line.strip()\n"
    src += "                if s.startswith('path:'):\n"
    src += "                    target = s[len('path:'):].strip().strip('\"').strip(\"'\")\n"
    src += "                    break\n"
    src += "    if target:\n"
    src += "        shutil.copyfile(TEMPLATE, target)\n"
    src += "if arg == 'plan':\n"
    src += "    os.makedirs('target', exist_ok=True)\n"
    src += "    with open(os.path.join('target', 'plan.json'), 'w', encoding='utf-8') as f:\n"
    src += "        f.write('{\"steps\": []}')\n"
    src += "if arg == 'test':\n"
    src += "    print('Tests: 1 passed, 0 failed, 0 errored')\n"
    src += "sys.exit(0)\n"
    script.write_text(src, encoding="utf-8")
    os.chmod(script, os.stat(script).st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return script


def make_workspace(tmp_path, files):
    w = tmp_path / "ws"
    sources = w / "sources"
    sources.mkdir(parents=True)
    toml = "[sources]\n"
    toml += "paths = [\"sources\"]\n"
    toml += "\n[output]\n"
    toml += "duckdb_path = " + json.dumps(str(tmp_path / "out.duckdb")) + "\n"
    (w / "factpull.toml").write_text(toml, encoding="utf-8")
    for name, text in files.items():
        (sources / name).write_text(text, encoding="utf-8")
    return str(w)


def test_compile_failure_reports_diagnostic_and_stops(tmp_path, monkeypatch, capsys):
    log_path = tmp_path / "dmt.log"
    dmt = make_fake_dmt(tmp_path, log_path, fail_compile=True)
    monkeypatch.setenv("FACTPULL_DMT", str(dmt))
    w = make_workspace(tmp_path, {"t.csv": "id\n1\n"})

    rc = build_task.main(["build", "--workspace", w])
    out, err = capsys.readouterr()

    assert rc == 1
    assert "factpull: dmt compile failed (exit 1)" in err
    assert "  models/factpull.yml:3: error E104: bad thing" in err
    assert log_path.read_text(encoding="utf-8").splitlines() == ["compile"]
    lines = out.splitlines()
    assert len(lines) >= 2
    assert lines[0] == "Read 1 table(s) from 1 source(s); skipped 0 source(s) of other kinds"
    assert lines[1].startswith("Model: 1 entities, 0 relationships -> ")


def test_no_table_or_conversation_sources(tmp_path, monkeypatch, capsys):
    log_path = tmp_path / "dmt.log"
    dmt = make_fake_dmt(tmp_path, log_path, fail_compile=False)
    monkeypatch.setenv("FACTPULL_DMT", str(dmt))
    w = make_workspace(tmp_path, {"memo.md": "# Memo\n\nSome notes.\n"})

    rc = build_task.main(["build", "--workspace", w])
    out, err = capsys.readouterr()

    assert rc == 1
    assert "factpull: no table or conversation sources found" in err


def test_dmt_not_found_returns_3(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("FACTPULL_DMT", "/no/such/dmt")
    w = make_workspace(tmp_path, {"t.csv": "id\n1\n"})

    rc = build_task.main(["build", "--workspace", w])
    out, err = capsys.readouterr()

    assert rc == 3
    assert err.startswith("factpull: ")