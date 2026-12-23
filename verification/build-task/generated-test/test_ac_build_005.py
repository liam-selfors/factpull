# hotdocs-criterion: sha256:d56eb17d6eedc909774c1eca1879edb3d99b20566206a94f5a3b299ba552a42e
import os
import stat
import sys

import pytest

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
        "log_path = " + repr(str(log_path)) + "\n"
        "template = " + repr(str(template)) + "\n"
        "arg = sys.argv[1] if len(sys.argv) > 1 else ''\n"
        "with open(log_path, 'a', encoding='utf-8') as fh:\n"
        "    fh.write(arg + '\\n')\n"
        "if arg == 'apply' and os.path.exists(template):\n"
        "    target = None\n"
        "    try:\n"
        "        with open('profiles.yml', encoding='utf-8') as fh:\n"
        "            for line in fh:\n"
        "                s = line.strip()\n"
        "                if s.startswith('path:'):\n"
        "                    v = s[len('path:'):].strip()\n"
        "                    if len(v) >= 2 and v[0] == v[-1] and v[0] in ('\"', \"'\"):\n"
        "                        v = v[1:-1]\n"
        "                    target = v\n"
        "                    break\n"
        "    except OSError:\n"
        "        target = None\n"
        "    if target:\n"
        "        shutil.copyfile(template, target)\n"
        "if arg == 'test':\n"
        "    print('Tests: 1 passed, 0 failed, 0errored'.replace('0errored', '0 errored'))\n"
        "sys.exit(0)\n"
    )
    make_executable(script, source)
    return script, log_path


def read_log(log_path):
    if not log_path.exists():
        return ""
    return log_path.read_text(encoding="utf-8")


def make_workspace(tmp_path, toml_extra=""):
    w = tmp_path / "w"
    (w / "sources").mkdir(parents=True)
    duckdb_path = tmp_path / "out.duckdb"
    text = toml_extra + "[output]\n" + "duckdb_path = " + repr(str(duckdb_path)) + "\n"
    (w / "factpull.toml").write_text(text, encoding="utf-8")
    return w


def test_bad_arguments_return_3_and_run_no_dmt(tmp_path, monkeypatch, capsys):
    script, log_path = make_fake_dmt(tmp_path)
    monkeypatch.setenv("FACTPULL_DMT", str(script))
    w = make_workspace(tmp_path)
    (w / "sources" / "t.csv").write_text("id,name\n1,Ada\n2,Bob\n", encoding="utf-8")
    monkeypatch.chdir(str(w))

    for argv in (["build", "--workspace"], ["build", "extra"], ["build", "--bogus"]):
        capsys.readouterr()
        code = build_task.main(list(argv))
        out, err = capsys.readouterr()
        assert code == 3, (argv, code, out, err)
        assert out == "", (argv, out)
        assert any(line.startswith("factpull: ") for line in err.splitlines()), (argv, err)
        assert read_log(log_path) == "", (argv, read_log(log_path))


def test_model_auth_failure_returns_1_and_runs_no_dmt(tmp_path, monkeypatch, capsys):
    script, log_path = make_fake_dmt(tmp_path)
    monkeypatch.setenv("FACTPULL_DMT", str(script))

    claude = tmp_path / "fake_claude.py"
    reply = '{"type": "result", "is_error": true, "result": "Please run /login"}'
    claude_source = (
        "#!" + sys.executable + "\n"
        "import sys\n"
        "sys.stdout.write(" + repr(reply + "\n") + ")\n"
        "sys.stdout.flush()\n"
        "sys.exit(1)\n"
    )
    make_executable(claude, claude_source)
    monkeypatch.setenv("FACTPULL_CLAUDE", str(claude))

    w = make_workspace(tmp_path, toml_extra='[model]\nprovider = "anthropic"\n\n')
    (w / "sources" / "standup.vtt").write_text(
        "WEBVTT\n\n00:00:01.000 --> 00:00:02.000\n<v Ada>We ship Friday.\n", encoding="utf-8"
    )
    monkeypatch.chdir(str(tmp_path))

    capsys.readouterr()
    code = build_task.main(["build", "--workspace", str(w)])
    out, err = capsys.readouterr()
    assert code == 1, (code, out, err)
    assert "factpull: model call failed (auth): " in err, err
    assert read_log(log_path) == "", read_log(log_path)