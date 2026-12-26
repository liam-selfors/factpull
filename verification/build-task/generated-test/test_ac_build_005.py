# hotdocs-criterion: sha256:2e48297cf435062c0e7ad48444bd808ca2ed14f7ecf86df0e614ae1d29a4c82b
import json
import os
import stat
import sys
from pathlib import Path

import pytest

import build_task


def _write_executable(path, text):
    path.write_text(text, encoding="utf-8")
    mode = os.stat(path).st_mode
    os.chmod(path, mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)


def _make_fake_dmt(tmp_path):
    log = tmp_path / "dmt.log"
    script = tmp_path / "fake_dmt"
    template = tmp_path / "template.duckdb"
    src = (
        "#!" + sys.executable + "\n"
        "import os\n"
        "import shutil\n"
        "import sys\n"
        "arg = sys.argv[1] if len(sys.argv) > 1 else ''\n"
        "with open(" + repr(str(log)) + ", 'a', encoding='utf-8') as f:\n"
        "    f.write(arg + '\\n')\n"
        "if arg == 'apply' and os.path.exists(" + repr(str(template)) + "):\n"
        "    target = None\n"
        "    if os.path.exists('profiles.yml'):\n"
        "        for line in open('profiles.yml', encoding='utf-8'):\n"
        "            s = line.strip()\n"
        "            if s.startswith('path:'):\n"
        "                target = s[len('path:'):].strip().strip(\"'\").strip('\"')\n"
        "    if target:\n"
        "        shutil.copyfile(" + repr(str(template)) + ", target)\n"
        "if arg == 'test':\n"
        "    print('Tests: 1 passed, 0 failed, 0 errored')\n"
        "sys.exit(0)\n"
    )
    _write_executable(script, src)
    return script, log


def _log_is_empty(log):
    return (not log.exists()) or log.read_text(encoding="utf-8") == ""


def _toml_str(value):
    return json.dumps(str(value))


def test_bad_arguments_return_3(tmp_path, monkeypatch, capsys):
    script, log = _make_fake_dmt(tmp_path)
    monkeypatch.setenv(build_task.DMT_ENV, str(script))
    monkeypatch.setenv("FACTPULL_DMT", str(script))

    w = tmp_path / "w"
    (w / "sources").mkdir(parents=True)
    (w / "factpull.toml").write_text(
        "[sources]\n"
        "paths = [\"sources\"]\n"
        "\n"
        "[output]\n"
        "duckdb_path = " + _toml_str(tmp_path / "out.duckdb") + "\n",
        encoding="utf-8",
    )
    (w / "sources" / "t.csv").write_text("id,name\n1,Ada\n2,Bob\n", encoding="utf-8")
    monkeypatch.chdir(w)

    for argv in (["build", "--workspace"], ["build", "extra"], ["build", "--bogus"]):
        capsys.readouterr()
        code = build_task.main(argv)
        out, err = capsys.readouterr()
        assert code == 3, (argv, code, out, err)
        assert out == "", (argv, out)
        assert any(line.startswith("factpull: ") for line in err.splitlines()), (argv, err)
        assert _log_is_empty(log), (argv, log.read_text(encoding="utf-8"))


def test_model_auth_failure_returns_1(tmp_path, monkeypatch, capsys):
    script, log = _make_fake_dmt(tmp_path)
    monkeypatch.setenv("FACTPULL_DMT", str(script))

    claude = tmp_path / "fake_claude"
    reply = '{"type": "result", "is_error": true, "result": "Please run /login"}'
    _write_executable(
        claude,
        "#!" + sys.executable + "\n"
        "import sys\n"
        "sys.stdout.write(" + repr(reply + "\n") + ")\n"
        "sys.stdout.flush()\n"
        "sys.exit(1)\n",
    )
    monkeypatch.setenv("FACTPULL_CLAUDE", str(claude))

    w = tmp_path / "w"
    (w / "sources").mkdir(parents=True)
    (w / "factpull.toml").write_text(
        "[sources]\n"
        "paths = [\"sources\"]\n"
        "\n"
        "[model]\n"
        "provider = \"anthropic\"\n"
        "\n"
        "[output]\n"
        "duckdb_path = " + _toml_str(tmp_path / "out.duckdb") + "\n",
        encoding="utf-8",
    )
    (w / "sources" / "standup.vtt").write_text(
        "WEBVTT\n\n00:00:01.000 --> 00:00:02.000\n<v Ada>We ship Friday.\n",
        encoding="utf-8",
    )
    monkeypatch.chdir(tmp_path)

    capsys.readouterr()
    code = build_task.main(["build", "--workspace", str(w)])
    out, err = capsys.readouterr()
    assert code == 1, (code, out, err)
    assert "factpull: model call failed (auth): " in err, err
    assert _log_is_empty(log), log.read_text(encoding="utf-8")