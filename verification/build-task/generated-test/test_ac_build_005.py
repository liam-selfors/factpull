# hotdocs-criterion: sha256:9454a8e077e9685037c990f0f9bea384649e815741844547c5e29a2f6c01a9f6
import os
import stat
import sys

import build_task


def _make_executable(path, source):
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(source)
    mode = os.stat(path).st_mode
    os.chmod(path, mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)


def _make_fake_dmt(tmp_path):
    log_path = str(tmp_path / "dmt.log")
    template = str(tmp_path / "template.duckdb")
    script = str(tmp_path / "fake_dmt")
    source = (
        "#!" + sys.executable + "\n"
        "import os\n"
        "import shutil\n"
        "import sys\n"
        "LOG = " + repr(log_path) + "\n"
        "TEMPLATE = " + repr(template) + "\n"
        "arg = sys.argv[1] if len(sys.argv) > 1 else ''\n"
        "with open(LOG, 'a', encoding='utf-8') as fh:\n"
        "    fh.write(arg + '\\n')\n"
        "if arg == 'apply' and os.path.exists(TEMPLATE):\n"
        "    target = None\n"
        "    if os.path.exists('profiles.yml'):\n"
        "        with open('profiles.yml', encoding='utf-8') as fh:\n"
        "            for line in fh:\n"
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
    _make_executable(script, source)
    return script, log_path


def _dmt_log_empty(log_path):
    if not os.path.exists(log_path):
        return True
    with open(log_path, encoding="utf-8") as fh:
        return fh.read() == ""


def _make_workspace(tmp_path, model_section):
    w = tmp_path / "w"
    (w / "sources").mkdir(parents=True)
    duckdb_path = str(tmp_path / "out.duckdb")
    text = (
        "[sources]\n"
        "paths = [" + repr("sources") + "]\n"
        "\n"
        + model_section
        + "[output]\n"
        "duckdb_path = " + repr(duckdb_path) + "\n"
    )
    (w / "factpull.toml").write_text(text, encoding="utf-8")
    return w


def test_bad_arguments_return_3_without_running_dmt(tmp_path, monkeypatch, capsys):
    dmt, log_path = _make_fake_dmt(tmp_path)
    monkeypatch.setenv("FACTPULL_DMT", dmt)
    w = _make_workspace(tmp_path, "")
    (w / "sources" / "t.csv").write_text("id,name\n1,Ada\n2,Bob\n", encoding="utf-8")
    monkeypatch.chdir(w)
    capsys.readouterr()

    for argv in (["build", "--workspace"], ["build", "extra"], ["build", "--bogus"]):
        code = build_task.main(argv)
        out, err = capsys.readouterr()
        assert code == 3, (argv, code, out, err)
        assert out == "", (argv, out)
        assert any(line.startswith("factpull: ") for line in err.splitlines()), (argv, err)

    assert _dmt_log_empty(log_path)


def test_model_auth_failure_returns_1_without_running_dmt(tmp_path, monkeypatch, capsys):
    dmt, log_path = _make_fake_dmt(tmp_path)
    monkeypatch.setenv("FACTPULL_DMT", dmt)
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)

    claude = str(tmp_path / "fake_claude")
    reply = '{"type": "result", "is_error": true, "result": "Please run /login"}'
    claude_source = (
        "#!" + sys.executable + "\n"
        "import sys\n"
        "try:\n"
        "    sys.stdin.read()\n"
        "except Exception:\n"
        "    pass\n"
        "print(" + repr(reply) + ")\n"
        "sys.exit(1)\n"
    )
    _make_executable(claude, claude_source)
    monkeypatch.setenv("FACTPULL_CLAUDE", claude)

    w = _make_workspace(tmp_path, "[model]\nprovider = " + repr("anthropic") + "\n\n")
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
    assert _dmt_log_empty(log_path)