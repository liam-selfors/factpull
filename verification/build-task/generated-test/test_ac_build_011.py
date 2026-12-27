# hotdocs-criterion: sha256:d52817051e5f9bb439d1acbe6be9036b5417d625e7c45a660ad8dc7e4a8c7620
import os
import stat
import sys

import build_task


def write_fake_dmt(tmp_path, log_path):
    script = tmp_path / "fake_dmt.py"
    src = (
        "#!" + sys.executable + "\n"
        "import os, shutil, sys\n"
        "log_path = " + repr(str(log_path)) + "\n"
        "template = " + repr(str(tmp_path / "template.duckdb")) + "\n"
        "arg = sys.argv[1] if len(sys.argv) > 1 else ''\n"
        "with open(log_path, 'a', encoding='utf-8') as fh:\n"
        "    fh.write(arg + '\\n')\n"
        "if arg == 'apply' and os.path.exists(template):\n"
        "    target = None\n"
        "    if os.path.exists('profiles.yml'):\n"
        "        for line in open('profiles.yml', encoding='utf-8'):\n"
        "            s = line.strip()\n"
        "            if s.startswith('path:'):\n"
        "                target = s[len('path:'):].strip().strip('\\'\"')\n"
        "    if target:\n"
        "        shutil.copyfile(template, target)\n"
        "if arg == 'test':\n"
        "    print('Tests: 1 passed, 0 failed, 0 errored')\n"
        "sys.exit(0)\n"
    )
    script.write_text(src, encoding="utf-8")
    script.chmod(script.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return script


def test_ac_build_011_invalid_json_returns_3_before_dmt(tmp_path, monkeypatch, capsys):
    w = tmp_path / "ws"
    sources = w / "sources"
    sources.mkdir(parents=True)
    (sources / "t.csv").write_text("id\n1\n", encoding="utf-8")
    (sources / "bad.json").write_text("{\"a\": }", encoding="utf-8")

    duckdb_path = tmp_path / "out.duckdb"
    toml = (
        "[sources]\n"
        "paths = [\"sources\"]\n"
        "\n"
        "[model]\n"
        "provider = \"none\"\n"
        "\n"
        "[output]\n"
        "duckdb_path = " + repr(str(duckdb_path)).replace("'", "\"") + "\n"
    )
    (w / "factpull.toml").write_text(toml, encoding="utf-8")

    log_path = tmp_path / "dmt.log"
    fake = write_fake_dmt(tmp_path, log_path)
    monkeypatch.setenv("FACTPULL_DMT", str(fake))

    repo_root = tmp_path / "repo"
    repo_root.mkdir()

    rc = build_task.main(["build", "--workspace", str(w)], repo_root=str(repo_root))
    captured = capsys.readouterr()

    assert rc == 3
    assert captured.err.startswith("factpull: ")
    assert "invalid JSON" in captured.err
    log_text = log_path.read_text(encoding="utf-8") if log_path.exists() else ""
    assert log_text == ""