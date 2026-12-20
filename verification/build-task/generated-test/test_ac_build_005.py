# hotdocs-criterion: sha256:37c5f8d14fc0c0038049672713b2862b1135e2fe4af5caf941b917df50d5d550
import json
import os
import stat
import sys

import pytest

import build_task


def _write_executable(path, body):
    text = "#!" + sys.executable + "\n" + body
    path.write_text(text, encoding="utf-8")
    mode = os.stat(str(path)).st_mode
    os.chmod(str(path), mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)


def _make_fake_dmt(tmp_path):
    log_path = tmp_path / "dmt.log"
    script = tmp_path / "fake_dmt"
    body = (
        "import sys\n"
        "log_path = " + repr(str(log_path)) + "\n"
        "arg = sys.argv[1] if len(sys.argv) > 1 else ''\n"
        "with open(log_path, 'a', encoding='utf-8') as fh:\n"
        "    fh.write(arg + '\\n')\n"
        "if arg == 'test':\n"
        "    print(" + repr("Tests: 1 passed, 0 failed, 0 errored") + ")\n"
        "sys.exit(0)\n"
    )
    _write_executable(script, body)
    return script, log_path


def _dmt_log_empty(log_path):
    if not log_path.exists():
        return True
    return log_path.read_text(encoding="utf-8") == ""


def _make_workspace(tmp_path, extra_toml=""):
    w = tmp_path / "ws"
    w.mkdir()
    duckdb_path = str(tmp_path / "out.duckdb")
    toml = extra_toml + "[output]\n" + "duckdb_path = " + json.dumps(duckdb_path) + "\n"
    (w / "factpull.toml").write_text(toml, encoding="utf-8")
    (w / "sources").mkdir()
    return w


@pytest.mark.parametrize(
    "argv",
    [["build", "--workspace"], ["build", "extra"], ["build", "--bogus"]],
)
def test_bad_arguments_return_3(tmp_path, monkeypatch, capsys, argv):
    w = _make_workspace(tmp_path)
    (w / "sources" / "t.csv").write_text("id,name\n1,Ada\n2,Bob\n", encoding="utf-8")
    dmt, log_path = _make_fake_dmt(tmp_path)
    monkeypatch.setenv("FACTPULL_DMT", str(dmt))
    monkeypatch.chdir(str(w))

    capsys.readouterr()
    rc = build_task.main(list(argv))
    out, err = capsys.readouterr()

    assert rc == 3
    assert out == ""
    assert any(line.startswith("factpull: ") for line in err.splitlines()), err
    assert _dmt_log_empty(log_path)


def test_model_call_failure_returns_1(tmp_path, monkeypatch, capsys):
    w = _make_workspace(tmp_path, '[model]\nprovider = "anthropic"\n\n')
    (w / "sources" / "standup.vtt").write_text(
        "WEBVTT\n\n00:00:01.000 --> 00:00:02.000\n<v Ada>We ship Friday.\n",
        encoding="utf-8",
    )
    dmt, log_path = _make_fake_dmt(tmp_path)
    monkeypatch.setenv("FACTPULL_DMT", str(dmt))

    claude = tmp_path / "fake_claude"
    reply = '{"type": "result", "is_error": true, "result": "Please run /login"}'
    body = (
        "import sys\n"
        "sys.stdout.write(" + repr(reply + "\n") + ")\n"
        "sys.stdout.flush()\n"
        "sys.exit(1)\n"
    )
    _write_executable(claude, body)
    monkeypatch.setenv("FACTPULL_CLAUDE", str(claude))
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    monkeypatch.chdir(str(w))

    capsys.readouterr()
    rc = build_task.main(["build", "--workspace", str(w)])
    out, err = capsys.readouterr()

    assert rc == 1
    assert "factpull: model call failed (auth): " in err, err
    assert _dmt_log_empty(log_path)