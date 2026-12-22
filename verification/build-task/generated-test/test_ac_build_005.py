# hotdocs-criterion: sha256:0770c1f106bf4bc71a93f5a8132b4c5ebb3e58e44a11c669e63f047631adcc25
import json
import os
import stat
import sys

import build_task


def make_executable(path, source):
    path.write_text(source, encoding="utf-8")
    mode = os.stat(str(path)).st_mode
    os.chmod(str(path), mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)


def make_fake_dmt(tmp_path):
    log_path = tmp_path / "dmt.log"
    template = tmp_path / "template.duckdb"
    script = tmp_path / "fake_dmt.py"
    source = (
        "#!" + sys.executable + "\n"
        "import os\n"
        "import shutil\n"
        "import sys\n"
        "LOG = " + repr(str(log_path)) + "\n"
        "TEMPLATE = " + repr(str(template)) + "\n"
        "arg = sys.argv[1] if len(sys.argv) > 1 else ''\n"
        "with open(LOG, 'a', encoding='utf-8') as fh:\n"
        "    fh.write(arg + '\\n')\n"
        "if arg == 'apply' and os.path.exists(TEMPLATE):\n"
        "    target = None\n"
        "    if os.path.exists('profiles.yml'):\n"
        "        with open('profiles.yml', encoding='utf-8') as fh:\n"
        "            for line in fh:\n"
        "                stripped = line.strip()\n"
        "                if stripped.startswith('path:'):\n"
        "                    value = stripped[len('path:'):].strip()\n"
        "                    if len(value) >= 2 and value[0] == value[-1] and value[0] in ('\"', \"'\"):\n"
        "                        value = value[1:-1]\n"
        "                    target = value\n"
        "                    break\n"
        "    if target:\n"
        "        shutil.copyfile(TEMPLATE, target)\n"
        "if arg == 'test':\n"
        "    print('Tests: 1 passed, 0 failed, 0 errored')\n"
        "sys.exit(0)\n"
    )
    make_executable(script, source)
    return script, log_path


def read_log(log_path):
    if not log_path.exists():
        return ""
    return log_path.read_text(encoding="utf-8")


def make_workspace(tmp_path, extra_toml=""):
    w = tmp_path / "w"
    (w / "sources").mkdir(parents=True)
    toml = (
        extra_toml
        + "[output]\n"
        + "duckdb_path = " + json.dumps(str(tmp_path / "factpull.duckdb")) + "\n"
    )
    (w / "factpull.toml").write_text(toml, encoding="utf-8")
    return w


def test_bad_arguments_return_3(tmp_path, monkeypatch, capsys):
    w = make_workspace(tmp_path)
    (w / "sources" / "t.csv").write_text("id,name\n1,Ada\n2,Bob\n", encoding="utf-8")
    dmt, log_path = make_fake_dmt(tmp_path)
    monkeypatch.setenv("FACTPULL_DMT", str(dmt))
    monkeypatch.chdir(str(w))

    for argv in (["build", "--workspace"], ["build", "extra"], ["build", "--bogus"]):
        capsys.readouterr()
        code = build_task.main(argv)
        captured = capsys.readouterr()
        assert code == 3, (argv, captured.err)
        assert captured.out == "", (argv, captured.out)
        lines = captured.err.splitlines()
        assert any(line.startswith("factpull: ") for line in lines), (argv, captured.err)

    assert read_log(log_path) == ""


def test_model_auth_failure_returns_1(tmp_path, monkeypatch, capsys):
    w = make_workspace(tmp_path, '[model]\nprovider = "anthropic"\n\n')
    (w / "sources" / "standup.vtt").write_text(
        "WEBVTT\n\n00:00:01.000 --> 00:00:02.000\n<v Ada>We ship Friday.\n",
        encoding="utf-8",
    )
    dmt, log_path = make_fake_dmt(tmp_path)
    monkeypatch.setenv("FACTPULL_DMT", str(dmt))

    claude = tmp_path / "fake_claude.py"
    reply = '{"type": "result", "is_error": true, "result": "Please run /login"}'
    claude_source = (
        "#!" + sys.executable + "\n"
        "import sys\n"
        "sys.stdout.write(" + repr(reply) + " + '\\n')\n"
        "sys.stdout.flush()\n"
        "sys.exit(1)\n"
    )
    make_executable(claude, claude_source)
    monkeypatch.setenv("FACTPULL_CLAUDE", str(claude))

    capsys.readouterr()
    code = build_task.main(["build", "--workspace", str(w)])
    captured = capsys.readouterr()
    assert code == 1, captured.err
    assert "factpull: model call failed (auth): " in captured.err, captured.err
    assert read_log(log_path) == ""