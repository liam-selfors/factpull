# hotdocs-criterion: sha256:5d2cdaadb2c48173ebb008293d66bc70ccd52ad98f4296f3755a0badb0b321d2
import os
import stat
import sys

import build_task


def _write_executable(path, source):
    path.write_text(source, encoding="utf-8")
    mode = os.stat(path).st_mode
    os.chmod(path, mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)


def _make_fake_dmt(tmp_path):
    log_path = tmp_path / "dmt.log"
    script = tmp_path / "fake_dmt"
    source = (
        "#!" + sys.executable + "\n"
        "import sys\n"
        "arg = sys.argv[1] if len(sys.argv) > 1 else ''\n"
        "with open(" + repr(str(log_path)) + ", 'a', encoding='utf-8') as f:\n"
        "    f.write(arg + '\\n')\n"
        "if arg == 'test':\n"
        "    print(" + repr("Tests: 1 passed, 0 failed, 0 errored") + ")\n"
        "sys.exit(0)\n"
    )
    _write_executable(script, source)
    return script, log_path


def _dmt_log_text(log_path):
    if not log_path.exists():
        return ""
    return log_path.read_text(encoding="utf-8")


def _has_factpull_line(err):
    return any(line.startswith("factpull: ") for line in err.splitlines())


def test_bad_arguments_return_3_without_running_dmt(tmp_path, monkeypatch, capsys):
    workspace = tmp_path / "w"
    workspace.mkdir()
    duckdb_path = tmp_path / "out.duckdb"
    (workspace / "factpull.toml").write_text(
        "[output]\n" + "duckdb_path = " + repr(str(duckdb_path)) + "\n",
        encoding="utf-8",
    )
    sources = workspace / "sources"
    sources.mkdir()
    (sources / "t.csv").write_text("id,name\n1,Ada\n2,Bob\n", encoding="utf-8")

    script, log_path = _make_fake_dmt(tmp_path)
    monkeypatch.setenv("FACTPULL_DMT", str(script))
    monkeypatch.chdir(workspace)

    empty_root = tmp_path / "repo_root"
    empty_root.mkdir()

    capsys.readouterr()
    for argv in (["build", "--workspace"], ["build", "extra"], ["build", "--bogus"]):
        code = build_task.main(argv, repo_root=str(empty_root))
        out, err = capsys.readouterr()
        assert code == 3, (argv, code, out, err)
        assert out == "", (argv, out)
        assert _has_factpull_line(err), (argv, err)

    assert _dmt_log_text(log_path) == ""


def test_model_auth_failure_returns_1(tmp_path, monkeypatch, capsys):
    workspace = tmp_path / "w"
    workspace.mkdir()
    duckdb_path = tmp_path / "out.duckdb"
    (workspace / "factpull.toml").write_text(
        "[model]\n"
        + "provider = " + repr("anthropic") + "\n"
        + "\n"
        + "[output]\n"
        + "duckdb_path = " + repr(str(duckdb_path)) + "\n",
        encoding="utf-8",
    )
    sources = workspace / "sources"
    sources.mkdir()
    (sources / "standup.vtt").write_text(
        "WEBVTT\n\n00:00:01.000 --> 00:00:02.000\n<v Ada>We ship Friday.\n",
        encoding="utf-8",
    )

    claude = tmp_path / "fake_claude"
    reply = '{"type": "result", "is_error": true, "result": "Please run /login"}'
    _write_executable(
        claude,
        "#!" + sys.executable + "\n"
        "import sys\n"
        "try:\n"
        "    sys.stdin.read()\n"
        "except Exception:\n"
        "    pass\n"
        "sys.stdout.write(" + repr(reply) + " + '\\n')\n"
        "sys.stdout.flush()\n"
        "sys.exit(1)\n",
    )

    script, log_path = _make_fake_dmt(tmp_path)
    monkeypatch.setenv("FACTPULL_DMT", str(script))
    monkeypatch.setenv("FACTPULL_CLAUDE", str(claude))
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    monkeypatch.chdir(workspace)

    empty_root = tmp_path / "repo_root"
    empty_root.mkdir()

    capsys.readouterr()
    code = build_task.main(["build", "--workspace", str(workspace)], repo_root=str(empty_root))
    out, err = capsys.readouterr()

    assert code == 1, (code, out, err)
    assert "factpull: model call failed (auth): " in err, err
    assert _dmt_log_text(log_path) == ""