# hotdocs-criterion: sha256:a19cd679c59fa79f2ea9f118490b27f0c668f0a3efd8c9c3b7e3e7c8b4d8adff
import json
import os
import sys

import build_task


def _write_executable(path, source):
    path.write_text(source, encoding="utf-8")
    os.chmod(str(path), 0o755)


def _make_fake_dmt(tmp_path):
    log_path = tmp_path / "dmt.log"
    script = tmp_path / "fake_dmt"
    source = (
        "#!" + sys.executable + "\n"
        "import sys\n"
        "LOG = " + repr(str(log_path)) + "\n"
        "arg = sys.argv[1] if len(sys.argv) > 1 else ''\n"
        "with open(LOG, 'a', encoding='utf-8') as f:\n"
        "    f.write(arg + '\\n')\n"
        "if arg == 'test':\n"
        "    print('Tests: 1 passed, 0 failed, 0 errored')\n"
        "sys.exit(0)\n"
    )
    _write_executable(script, source)
    return script, log_path


def _log_text(log_path):
    if not log_path.exists():
        return ""
    return log_path.read_text(encoding="utf-8")


def _toml_str(value):
    return json.dumps(str(value))


def test_bad_arguments_return_3_and_run_nothing(tmp_path, monkeypatch, capsys):
    dmt, log_path = _make_fake_dmt(tmp_path)
    monkeypatch.setenv("FACTPULL_DMT", str(dmt))

    w = tmp_path / "w"
    (w / "sources").mkdir(parents=True)
    (w / "factpull.toml").write_text(
        "[output]\nduckdb_path = " + _toml_str(tmp_path / "out.duckdb") + "\n",
        encoding="utf-8",
    )
    (w / "sources" / "t.csv").write_text("id,name\n1,Ada\n2,Bob\n", encoding="utf-8")
    monkeypatch.chdir(str(w))

    for argv in (["build", "--workspace"], ["build", "extra"], ["build", "--bogus"]):
        capsys.readouterr()
        code = build_task.main(list(argv))
        captured = capsys.readouterr()
        assert code == 3, (argv, code, captured.err)
        assert captured.out == "", (argv, captured.out)
        assert any(
            line.startswith("factpull: ") for line in captured.err.splitlines()
        ), (argv, captured.err)
        assert _log_text(log_path) == "", argv


def test_model_call_auth_failure_returns_1(tmp_path, monkeypatch, capsys):
    dmt, log_path = _make_fake_dmt(tmp_path)
    monkeypatch.setenv("FACTPULL_DMT", str(dmt))
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)

    claude = tmp_path / "fake_claude"
    reply = '{"type": "result", "is_error": true, "result": "Please run /login"}'
    source = (
        "#!" + sys.executable + "\n"
        "import sys\n"
        "sys.stdout.write(" + repr(reply + "\n") + ")\n"
        "sys.stdout.flush()\n"
        "sys.exit(1)\n"
    )
    _write_executable(claude, source)
    monkeypatch.setenv("FACTPULL_CLAUDE", str(claude))

    w = tmp_path / "w"
    (w / "sources").mkdir(parents=True)
    (w / "factpull.toml").write_text(
        "[model]\nprovider = \"anthropic\"\n\n"
        "[output]\nduckdb_path = " + _toml_str(tmp_path / "out.duckdb") + "\n",
        encoding="utf-8",
    )
    (w / "sources" / "standup.vtt").write_text(
        "WEBVTT\n\n00:00:01.000 --> 00:00:02.000\n<v Ada>We ship Friday.\n",
        encoding="utf-8",
    )
    monkeypatch.chdir(str(tmp_path))

    capsys.readouterr()
    code = build_task.main(["build", "--workspace", str(w)])
    captured = capsys.readouterr()

    assert code == 1, (code, captured.out, captured.err)
    assert "factpull: model call failed (auth): " in captured.err, captured.err
    assert _log_text(log_path) == ""