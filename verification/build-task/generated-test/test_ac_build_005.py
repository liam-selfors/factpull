# hotdocs-criterion: sha256:3eef0e9067dfff3ca67e9b4009a816a4af3992392a1b35ba9540e960c088ae84
import os
import stat
import sys
from pathlib import Path

import build_task


def _make_executable(path, source):
    path.write_text(source, encoding="utf-8")
    mode = os.stat(path).st_mode
    os.chmod(path, mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)


def _write_fake_dmt(tmp_path):
    log = tmp_path / "dmt.log"
    script = tmp_path / "fake_dmt.py"
    source = (
        "#!" + sys.executable + "\n"
        "import sys\n"
        "log_path = " + repr(str(log)) + "\n"
        "arg = sys.argv[1] if len(sys.argv) > 1 else ''\n"
        "with open(log_path, 'a', encoding='utf-8') as fh:\n"
        "    fh.write(arg + '\\n')\n"
        "if arg == 'test':\n"
        "    print('Tests: 1 passed, 0 failed, 0errored'.replace('0errored', '0 errored'))\n"
        "sys.exit(0)\n"
    )
    _make_executable(script, source)
    return script, log


def _write_fake_claude(tmp_path):
    script = tmp_path / "fake_claude.py"
    reply = '{"type": "result", "is_error": true, "result": "Please run /login"}'
    source = (
        "#!" + sys.executable + "\n"
        "import sys\n"
        "sys.stdout.write(" + repr(reply) + " + '\\n')\n"
        "sys.stdout.flush()\n"
        "sys.exit(1)\n"
    )
    _make_executable(script, source)
    return script


def _dmt_log_empty(log):
    return (not log.exists()) or log.read_text(encoding="utf-8") == ""


def _has_factpull_line(text):
    return any(line.startswith("factpull: ") for line in text.splitlines())


def _empty_repo_root(tmp_path):
    repo = tmp_path / "repo"
    repo.mkdir()
    return str(repo)


def test_bad_arguments_return_3_without_running_dmt(tmp_path, monkeypatch, capsys):
    dmt_script, dmt_log = _write_fake_dmt(tmp_path)
    monkeypatch.setenv("FACTPULL_DMT", str(dmt_script))

    w = tmp_path / "w"
    (w / "sources").mkdir(parents=True)
    duckdb_path = str(tmp_path / "out.duckdb")
    (w / "factpull.toml").write_text(
        "[output]\nduckdb_path = " + repr(duckdb_path) + "\n", encoding="utf-8"
    )
    (w / "sources" / "t.csv").write_bytes(b"id,name\n1,Ada\n")

    repo_root = _empty_repo_root(tmp_path)
    monkeypatch.chdir(w)
    capsys.readouterr()

    for argv in (["build", "--workspace"], ["build", "extra"], ["build", "--bogus"]):
        code = build_task.main(list(argv), repo_root=repo_root)
        out, err = capsys.readouterr()
        assert code == 3, (argv, code, out, err)
        assert out == "", (argv, out)
        assert _has_factpull_line(err), (argv, err)

    assert _dmt_log_empty(dmt_log)


def test_model_auth_failure_returns_1(tmp_path, monkeypatch, capsys):
    dmt_script, dmt_log = _write_fake_dmt(tmp_path)
    claude_script = _write_fake_claude(tmp_path)
    monkeypatch.setenv("FACTPULL_DMT", str(dmt_script))
    monkeypatch.setenv("FACTPULL_CLAUDE", str(claude_script))

    w = tmp_path / "w"
    (w / "sources").mkdir(parents=True)
    duckdb_path = str(tmp_path / "out.duckdb")
    (w / "factpull.toml").write_text(
        "[model]\nprovider = " + repr("anthropic") + "\n\n"
        "[output]\nduckdb_path = " + repr(duckdb_path) + "\n",
        encoding="utf-8",
    )
    vtt = "WEBVTT\n\n00:00:01.000 --> 00:00:02.000\n<v Ada>We ship Friday.\n"
    (w / "sources" / "standup.vtt").write_bytes(vtt.encode("utf-8"))

    repo_root = _empty_repo_root(tmp_path)
    monkeypatch.chdir(tmp_path)
    capsys.readouterr()

    code = build_task.main(["build", "--workspace", str(w)], repo_root=repo_root)
    out, err = capsys.readouterr()

    assert code == 1, (code, out, err)
    assert "factpull: model call failed (auth): " in err, err
    assert _dmt_log_empty(dmt_log)