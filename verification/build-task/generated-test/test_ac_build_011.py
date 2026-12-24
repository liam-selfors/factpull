# hotdocs-criterion: sha256:78c93582f0ee2f693ab8d58b76bd405e9242b5ec2be58ae7c99c09876af9a0a0
import os
import stat
import sys

import build_task


def make_fake_dmt(tmp_path):
    log_path = tmp_path / "dmt.log"
    script_path = tmp_path / "fake_dmt.py"
    template = tmp_path / "template.duckdb"
    src = (
        "#!" + sys.executable + "\n"
        "import os, shutil, sys\n"
        "arg = sys.argv[1] if len(sys.argv) > 1 else ''\n"
        "with open(" + repr(str(log_path)) + ", 'a', encoding='utf-8') as f:\n"
        "    f.write(arg + '\\n')\n"
        "if arg == 'apply' and os.path.exists(" + repr(str(template)) + "):\n"
        "    target = None\n"
        "    if os.path.exists('profiles.yml'):\n"
        "        with open('profiles.yml', encoding='utf-8') as pf:\n"
        "            for line in pf:\n"
        "                s = line.strip()\n"
        "                if s.startswith('path:'):\n"
        "                    target = s[len('path:'):].strip().strip(" + repr("'\"") + ")\n"
        "                    break\n"
        "    if target:\n"
        "        shutil.copyfile(" + repr(str(template)) + ", target)\n"
        "if arg == 'test':\n"
        "    print('Tests: 1 passed, 0 failed, 0 errored')\n"
        "sys.exit(0)\n"
    )
    script_path.write_text(src, encoding="utf-8")
    mode = os.stat(script_path).st_mode
    os.chmod(script_path, mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return script_path, log_path


def make_workspace(tmp_path):
    w = tmp_path / "ws"
    sources = w / "sources"
    sources.mkdir(parents=True)
    (sources / "t.csv").write_text("id\n1\n", encoding="utf-8")
    (sources / "bad.json").write_text('{"a": }', encoding="utf-8")
    toml = (
        "[sources]\n"
        "paths = [\"sources\"]\n"
        "\n"
        "[model]\n"
        "provider = \"none\"\n"
        "\n"
        "[output]\n"
        "duckdb_path = " + repr(str(tmp_path / "out.duckdb")) + "\n"
    )
    (w / "factpull.toml").write_text(toml, encoding="utf-8")
    return w


def test_ac_build_011_invalid_json_returns_3_without_dmt(tmp_path, monkeypatch, capsys):
    script_path, log_path = make_fake_dmt(tmp_path)
    monkeypatch.setenv("FACTPULL_DMT", str(script_path))
    w = make_workspace(tmp_path)

    code = build_task.main(["build", "--workspace", str(w)])
    captured = capsys.readouterr()

    assert code == 3
    assert captured.err.startswith("factpull: "), captured.err
    assert "invalid JSON" in captured.err, captured.err
    log_text = log_path.read_text(encoding="utf-8") if log_path.exists() else ""
    assert log_text == ""