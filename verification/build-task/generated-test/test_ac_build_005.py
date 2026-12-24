# hotdocs-criterion: sha256:a08dfa051ea7e58fe8aa1c51c4b3834731a418ff9ed561e89e036781fd9c65cf
import json
import os
import stat
import sys

import build_task


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def make_executable(path, source):
    with open(path, "w", encoding="utf-8") as f:
        f.write(source)
    os.chmod(path, os.stat(path).st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)


def make_fake_dmt(tmp_path):
    log_path = str(tmp_path / "dmt.log")
    template = str(tmp_path / "template.duckdb")
    script = str(tmp_path / "fake_dmt.py")
    source = (
        "#!" + sys.executable + "\n"
        "import os, shutil, sys\n"
        "LOG = " + repr(log_path) + "\n"
        "TEMPLATE = " + repr(template) + "\n"
        "arg = sys.argv[1] if len(sys.argv) > 1 else ''\n"
        "with open(LOG, 'a', encoding='utf-8') as f:\n"
        "    f.write(arg + '\\n')\n"
        "if arg == 'apply' and os.path.exists(TEMPLATE) and os.path.exists('profiles.yml'):\n"
        "    target = None\n"
        "    with open('profiles.yml', encoding='utf-8') as f:\n"
        "        for line in f:\n"
        "            s = line.strip()\n"
        "            if s.startswith('path:'):\n"
        "                target = s[len('path:'):].strip().strip('\\'\"')\n"
        "                break\n"
        "    if target:\n"
        "        shutil.copyfile(TEMPLATE, target)\n"
        "if arg == 'test':\n"
        "    print('Tests: 1 passed, 0 failed, 0 errored')\n"
        "sys.exit(0)\n"
    )
    make_executable(script, source)
    return script, log_path


def dmt_log_text(log_path):
    if not os.path.exists(log_path):
        return ""
    with open(log_path, encoding="utf-8") as f:
        return f.read()


def write_toml(workspace, tmp_path, extra=""):
    text = (
        "[sources]\n"
        "paths = [\"sources\"]\n"
        "\n"
        + extra
        + "[output]\n"
        "duckdb_path = " + json.dumps(str(tmp_path / "out.duckdb")) + "\n"
    )
    with open(os.path.join(workspace, "factpull.toml"), "w", encoding="utf-8") as f:
        f.write(text)


def test_bad_arguments_return_3_and_run_no_dmt(tmp_path, monkeypatch, capsys):
    w = tmp_path / "w"
    (w / "sources").mkdir(parents=True)
    write_toml(str(w), tmp_path)
    with open(w / "sources" / "t.csv", "w", encoding="utf-8") as f:
        f.write("id,name\n1,Ada\n2,Bob\n")
    script, log_path = make_fake_dmt(tmp_path)
    monkeypatch.setenv("FACTPULL_DMT", script)
    monkeypatch.chdir(str(w))

    for argv in (["build", "--workspace"], ["build", "extra"], ["build", "--bogus"]):
        capsys.readouterr()
        code = build_task.main(argv)
        out, err = capsys.readouterr()
        assert code == 3, (argv, code, out, err)
        assert out == "", (argv, out)
        assert any(line.startswith("factpull: ") for line in err.splitlines()), (argv, err)
        assert dmt_log_text(log_path).strip() == "", (argv, dmt_log_text(log_path))


def test_model_call_auth_failure_returns_1(tmp_path, monkeypatch, capsys):
    w = tmp_path / "w"
    (w / "sources").mkdir(parents=True)
    write_toml(str(w), tmp_path, extra="[model]\nprovider = \"anthropic\"\n\n")
    with open(w / "sources" / "standup.vtt", "w", encoding="utf-8") as f:
        f.write("WEBVTT\n\n00:00:01.000 --> 00:00:02.000\n<v Ada>We ship Friday.\n")
    script, log_path = make_fake_dmt(tmp_path)
    monkeypatch.setenv("FACTPULL_DMT", script)

    claude = str(tmp_path / "fake_claude.py")
    reply = '{"type": "result", "is_error": true, "result": "Please run /login"}'
    make_executable(
        claude,
        "#!" + sys.executable + "\n"
        "import sys\n"
        "print(" + repr(reply) + ")\n"
        "sys.exit(1)\n",
    )
    monkeypatch.setenv("FACTPULL_CLAUDE", claude)
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    monkeypatch.chdir(str(tmp_path))

    capsys.readouterr()
    code = build_task.main(["build", "--workspace", str(w)])
    out, err = capsys.readouterr()
    assert code == 1, (code, out, err)
    assert "factpull: model call failed (auth): " in err, err
    assert dmt_log_text(log_path).strip() == "", dmt_log_text(log_path)