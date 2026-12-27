# hotdocs-criterion: sha256:e8482e565eea5cdf2a5c19632f8242b8493bef5a6552d59ed0b055a42726ce63
import json
import os
import stat
import sys

import build_task


def _write_executable(path, text):
    path.write_text(text, encoding="utf-8")
    mode = os.stat(path).st_mode
    os.chmod(path, mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)


def _fake_dmt(tmp_path):
    log = tmp_path / "dmt.log"
    template = tmp_path / "template.duckdb"
    script = tmp_path / "fake_dmt.py"
    src = (
        "#!" + sys.executable + "\n"
        "import os, shutil, sys\n"
        "LOG = " + repr(str(log)) + "\n"
        "TEMPLATE = " + repr(str(template)) + "\n"
        "arg = sys.argv[1] if len(sys.argv) > 1 else ''\n"
        "with open(LOG, 'a', encoding='utf-8') as f:\n"
        "    f.write(arg + '\\n')\n"
        "if arg == 'apply' and os.path.exists(TEMPLATE):\n"
        "    target = None\n"
        "    if os.path.exists('profiles.yml'):\n"
        "        with open('profiles.yml', encoding='utf-8') as f:\n"
        "            for line in f:\n"
        "                s = line.strip()\n"
        "                if s.startswith('path:'):\n"
        "                    v = s[len('path:'):].strip()\n"
        "                    if len(v) >= 2 and v[0] == v[-1] and v[0] in ('\"', \"'\"):\n"
        "                        v = v[1:-1]\n"
        "                    target = v\n"
        "                    break\n"
        "    if target:\n"
        "        shutil.copyfile(TEMPLATE, target)\n"
        "if arg == 'test':\n"
        "    print('Tests: 1 passed, 0 failed, 0 errored')\n"
        "sys.exit(0)\n"
    )
    _write_executable(script, src)
    return script, log


def _toml_str(value):
    return json.dumps(value)


def _make_workspace(tmp_path, extra_model=False):
    w = tmp_path / "w"
    (w / "sources").mkdir(parents=True)
    text = "[sources]\npaths = [\"sources\"]\n\n"
    if extra_model:
        text += "[model]\nprovider = \"anthropic\"\n\n"
    text += "[output]\nduckdb_path = " + _toml_str(str(tmp_path / "out.duckdb")) + "\n"
    (w / "factpull.toml").write_text(text, encoding="utf-8")
    return w


def _log_empty(log):
    return (not log.exists()) or log.read_text(encoding="utf-8") == ""


def test_bad_arguments_return_3_and_run_no_dmt(tmp_path, monkeypatch, capsys):
    script, log = _fake_dmt(tmp_path)
    monkeypatch.setenv("FACTPULL_DMT", str(script))
    w = _make_workspace(tmp_path)
    (w / "sources" / "t.csv").write_text("id,name\n1,Ada\n2,Bob\n", encoding="utf-8")
    monkeypatch.chdir(w)

    for argv in (["build", "--workspace"], ["build", "extra"], ["build", "--bogus"]):
        capsys.readouterr()
        code = build_task.main(argv)
        out, err = capsys.readouterr()
        assert code == 3, (argv, code, out, err)
        assert out == "", (argv, out)
        assert any(line.startswith("factpull: ") for line in err.splitlines()), (argv, err)
        assert _log_empty(log), (argv, log.read_text(encoding="utf-8"))


def test_model_auth_failure_returns_1_and_runs_no_dmt(tmp_path, monkeypatch, capsys):
    script, log = _fake_dmt(tmp_path)
    monkeypatch.setenv("FACTPULL_DMT", str(script))
    w = _make_workspace(tmp_path, extra_model=True)
    (w / "sources" / "standup.vtt").write_text(
        "WEBVTT\n\n00:00:01.000 --> 00:00:02.000\n<v Ada>We ship Friday.\n", encoding="utf-8"
    )
    claude = tmp_path / "fake_claude.py"
    reply = '{"type": "result", "is_error": true, "result": "Please run /login"}'
    claude_src = (
        "#!" + sys.executable + "\n"
        "import sys\n"
        "try:\n"
        "    sys.stdin.read()\n"
        "except Exception:\n"
        "    pass\n"
        "sys.stdout.write(" + repr(reply) + " + '\\n')\n"
        "sys.stdout.flush()\n"
        "sys.exit(1)\n"
    )
    _write_executable(claude, claude_src)
    monkeypatch.setenv("FACTPULL_CLAUDE", str(claude))
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    monkeypatch.chdir(tmp_path)

    capsys.readouterr()
    code = build_task.main(["build", "--workspace", str(w)])
    out, err = capsys.readouterr()
    assert code == 1, (code, out, err)
    assert "factpull: model call failed (auth): " in err, err
    assert _log_empty(log), log.read_text(encoding="utf-8")