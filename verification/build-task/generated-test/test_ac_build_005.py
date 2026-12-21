# hotdocs-criterion: sha256:4d96e88c594d8518f3120ab690f58d5403a5adf22551a21be0160add527f230f
import json
import os
import stat
import sys

import pytest

import build_task


def make_executable(path, source):
    path.write_text(source, encoding="utf-8")
    mode = os.stat(path).st_mode
    os.chmod(path, mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)


def make_fake_dmt(tmp_path):
    log = tmp_path / "dmt.log"
    script = tmp_path / "fake_dmt"
    source = (
        "#!" + sys.executable + "\n"
        "import sys\n"
        "with open(" + repr(str(log)) + ", 'a', encoding='utf-8') as fh:\n"
        "    fh.write((sys.argv[1] if len(sys.argv) > 1 else '') + '\\n')\n"
        "if len(sys.argv) > 1 and sys.argv[1] == 'test':\n"
        "    print('Tests: 1 passed, 0 failed, 0 errored')\n"
        "sys.exit(0)\n"
    )
    make_executable(script, source)
    return script, log


def read_log(log):
    if not log.exists():
        return ""
    return log.read_text(encoding="utf-8")


def make_workspace(tmp_path, extra_toml=""):
    w = tmp_path / "w"
    (w / "sources").mkdir(parents=True)
    duckdb_path = tmp_path / "out.duckdb"
    toml = extra_toml + "[output]\nduckdb_path = " + json.dumps(str(duckdb_path)) + "\n"
    (w / "factpull.toml").write_text(toml, encoding="utf-8")
    return w


def test_bad_arguments_return_3_without_running_dmt(tmp_path, monkeypatch, capsys):
    w = make_workspace(tmp_path)
    (w / "sources" / "t.csv").write_text("id,name\n1,Ada\n2,Bob\n", encoding="utf-8")
    dmt, log = make_fake_dmt(tmp_path)
    monkeypatch.setenv("FACTPULL_DMT", str(dmt))
    repo_root = tmp_path / "repo"
    repo_root.mkdir()

    for argv in (["build", "--workspace"], ["build", "extra"], ["build", "--bogus"]):
        capsys.readouterr()
        code = build_task.main(list(argv), repo_root=str(repo_root))
        out, err = capsys.readouterr()
        assert code == 3, (argv, code, out, err)
        assert out == "", (argv, out)
        assert any(line.startswith("factpull: ") for line in err.splitlines()), (argv, err)
        assert read_log(log) == "", (argv, read_log(log))


def test_model_auth_failure_returns_1(tmp_path, monkeypatch, capsys):
    w = make_workspace(tmp_path, '[model]\nprovider = "anthropic"\n\n')
    (w / "sources" / "standup.vtt").write_text(
        "WEBVTT\n\n00:00:01.000 --> 00:00:02.000\n<v Ada>We ship Friday.\n",
        encoding="utf-8",
    )
    dmt, log = make_fake_dmt(tmp_path)
    monkeypatch.setenv("FACTPULL_DMT", str(dmt))

    reply = '{"type": "result", "is_error": true, "result": "Please run /login"}'
    claude = tmp_path / "fake_claude"
    claude_source = (
        "#!" + sys.executable + "\n"
        "import sys\n"
        "sys.stdout.write(" + repr(reply + "\n") + ")\n"
        "sys.stdout.flush()\n"
        "sys.exit(1)\n"
    )
    make_executable(claude, claude_source)
    monkeypatch.setenv("FACTPULL_CLAUDE", str(claude))
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)

    repo_root = tmp_path / "repo"
    repo_root.mkdir()

    capsys.readouterr()
    code = build_task.main(["build", "--workspace", str(w)], repo_root=str(repo_root))
    out, err = capsys.readouterr()
    assert code == 1, (code, out, err)
    assert "factpull: model call failed (auth): " in err, err
    assert read_log(log) == "", read_log(log)