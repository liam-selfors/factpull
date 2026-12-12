# hotdocs-criterion: sha256:faeae2552b51f61a577b7c0a9d3c4da4858f25054fea64e11afa4b5d2b5be215
"""AC-BUILD-005: argument errors and model-call failures (R-BUILD-003)."""

import json
import os
import stat
import sys

import build_task


def _make_executable(path, source):
    path.write_text(source, encoding="utf-8")
    mode = os.stat(path).st_mode
    os.chmod(path, mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)


def _make_fake_dmt(tmp_path):
    log_path = tmp_path / "dmt.log"
    script = tmp_path / "fake_dmt.py"
    source = (
        "#!" + sys.executable + "\n"
        "import sys\n"
        "arg = sys.argv[1] if len(sys.argv) > 1 else ''\n"
        "with open(" + repr(str(log_path)) + ", 'a', encoding='utf-8') as fh:\n"
        "    fh.write(arg + '\\n')\n"
        "if arg == 'test':\n"
        "    print(" + repr("Tests: 1 passed, 0 failed, 0 errored") + ")\n"
        "sys.exit(0)\n"
    )
    _make_executable(script, source)
    return script, log_path


def _log_is_empty(log_path):
    if not log_path.exists():
        return True
    return log_path.read_text(encoding="utf-8").strip() == ""


def _make_workspace(tmp_path, extra_toml=""):
    workspace = tmp_path / "w"
    (workspace / "sources").mkdir(parents=True)
    duckdb_path = str(tmp_path / "out.duckdb")
    toml_text = extra_toml + "[output]\nduckdb_path = " + json.dumps(duckdb_path) + "\n"
    (workspace / "factpull.toml").write_text(toml_text, encoding="utf-8")
    return workspace


def _empty_repo_root(tmp_path):
    repo_root = tmp_path / "repo"
    repo_root.mkdir()
    return str(repo_root)


def test_bad_arguments_return_3_without_running_dmt(tmp_path, monkeypatch, capsys):
    workspace = _make_workspace(tmp_path)
    (workspace / "sources" / "t.csv").write_text("id,name\n1,Ada\n2,Bob\n", encoding="utf-8")
    dmt_script, log_path = _make_fake_dmt(tmp_path)
    monkeypatch.setenv("FACTPULL_DMT", str(dmt_script))
    monkeypatch.chdir(workspace)
    repo_root = _empty_repo_root(tmp_path)

    for argv in (["build", "--workspace"], ["build", "extra"], ["build", "--bogus"]):
        capsys.readouterr()
        code = build_task.main(list(argv), repo_root=repo_root)
        captured = capsys.readouterr()
        assert code == 3, (argv, code, captured.err)
        assert captured.out == "", (argv, captured.out)
        assert any(
            line.startswith("factpull: ") for line in captured.err.splitlines()
        ), (argv, captured.err)
        assert _log_is_empty(log_path), (argv, log_path.read_text(encoding="utf-8"))


def test_model_call_auth_failure_returns_1(tmp_path, monkeypatch, capsys):
    workspace = _make_workspace(tmp_path, '[model]\nprovider = "anthropic"\n\n')
    (workspace / "sources" / "standup.vtt").write_text(
        "WEBVTT\n\n00:00:01.000 --> 00:00:02.000\n<v Ada>We ship Friday.\n",
        encoding="utf-8",
    )
    dmt_script, log_path = _make_fake_dmt(tmp_path)
    monkeypatch.setenv("FACTPULL_DMT", str(dmt_script))

    claude_script = tmp_path / "fake_claude.py"
    reply = '{"type": "result", "is_error": true, "result": "Please run /login"}'
    claude_source = (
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
    _make_executable(claude_script, claude_source)
    monkeypatch.setenv("FACTPULL_CLAUDE", str(claude_script))
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)

    repo_root = _empty_repo_root(tmp_path)
    capsys.readouterr()
    code = build_task.main(["build", "--workspace", str(workspace)], repo_root=repo_root)
    captured = capsys.readouterr()

    assert code == 1, (code, captured.out, captured.err)
    assert "factpull: model call failed (auth): " in captured.err, captured.err
    assert _log_is_empty(log_path), log_path.read_text(encoding="utf-8")