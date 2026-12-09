# hotdocs-criterion: sha256:f6940f342c1a7ab4a60ebbe265f084a6976a7553e2e46f171f835e7d593ef9ff
import os
import stat
import sys

import pytest

import build_task


def _write_executable(path, body):
    path.write_text(body, encoding="utf-8")
    mode = os.stat(str(path)).st_mode
    os.chmod(str(path), mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)


def _make_fake_dmt(tmp_path):
    log = tmp_path / "dmt.log"
    script = tmp_path / "fake_dmt.py"
    body = (
        "#!" + sys.executable + "\n"
        "import sys\n"
        "arg = sys.argv[1] if len(sys.argv) > 1 else ''\n"
        "with open(" + repr(str(log)) + ", 'a', encoding='utf-8') as f:\n"
        "    f.write(arg + '\\n')\n"
        "if arg == 'test':\n"
        "    print(" + repr("Tests: 1 passed, 0 failed, 0 errored") + ")\n"
        "sys.exit(0)\n"
    )
    _write_executable(script, body)
    return script, log


def _log_text(log):
    if not log.exists():
        return ""
    return log.read_text(encoding="utf-8")


def _make_workspace(tmp_path, model_provider=None):
    w = tmp_path / "w"
    w.mkdir()
    (w / "sources").mkdir()
    toml = ""
    if model_provider is not None:
        toml += "[model]\n"
        toml += "provider = " + '"' + model_provider + '"' + "\n\n"
    toml += "[output]\n"
    toml += "duckdb_path = " + repr(str(tmp_path / "out.duckdb")).replace("'", '"') + "\n"
    (w / "factpull.toml").write_text(toml, encoding="utf-8")
    return w


@pytest.mark.parametrize(
    "argv",
    [["build", "--workspace"], ["build", "extra"], ["build", "--bogus"]],
)
def test_bad_arguments_return_3(tmp_path, monkeypatch, capsys, argv):
    script, log = _make_fake_dmt(tmp_path)
    monkeypatch.setenv("FACTPULL_DMT", str(script))
    w = _make_workspace(tmp_path)
    (w / "sources" / "t.csv").write_text("id,name\n1,Ada\n2,Bob\n", encoding="utf-8")
    monkeypatch.chdir(str(w))

    capsys.readouterr()
    code = build_task.main(list(argv))
    out, err = capsys.readouterr()

    assert code == 3
    assert out == ""
    assert any(line.startswith("factpull: ") for line in err.splitlines()), err
    assert _log_text(log) == ""


def test_model_auth_failure_returns_1(tmp_path, monkeypatch, capsys):
    script, log = _make_fake_dmt(tmp_path)
    monkeypatch.setenv("FACTPULL_DMT", str(script))

    claude = tmp_path / "fake_claude.py"
    reply = '{"type": "result", "is_error": true, "result": "Please run /login"}'
    claude_body = (
        "#!" + sys.executable + "\n"
        "import sys\n"
        "try:\n"
        "    sys.stdin.read()\n"
        "except Exception:\n"
        "    pass\n"
        "print(" + repr(reply) + ")\n"
        "sys.exit(1)\n"
    )
    _write_executable(claude, claude_body)
    monkeypatch.setenv("FACTPULL_CLAUDE", str(claude))

    w = _make_workspace(tmp_path, model_provider="anthropic")
    vtt = "WEBVTT\n\n00:00:01.000 --> 00:00:02.000\n<v Ada>We ship Friday.\n"
    (w / "sources" / "standup.vtt").write_text(vtt, encoding="utf-8")

    capsys.readouterr()
    code = build_task.main(["build", "--workspace", str(w)])
    out, err = capsys.readouterr()

    assert code == 1
    assert "factpull: model call failed (auth): " in err, err
    assert _log_text(log) == ""