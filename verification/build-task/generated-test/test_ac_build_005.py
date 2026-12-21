# hotdocs-criterion: sha256:0d8fdeb245831cb35b831503fbb2b3470b3b757cd0154372341dc1d4291a50a1
import json
import os
import stat
import sys

import build_task


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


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
        "arg = sys.argv[1] if len(sys.argv) > 1 else ''\n"
        "with open(" + repr(str(log_path)) + ", 'a', encoding='utf-8') as f:\n"
        "    f.write(arg + '\\n')\n"
        "if arg == " + repr("test") + ":\n"
        "    print(" + repr("Tests: 1 passed, 0 failed, 0 errored") + ")\n"
        "sys.exit(0)\n"
    )
    _write_executable(script, body)
    return script, log_path


def _dmt_log_text(log_path):
    if not log_path.exists():
        return ""
    return log_path.read_text(encoding="utf-8")


def _make_workspace(tmp_path, name, extra_toml=""):
    w = tmp_path / name
    (w / "sources").mkdir(parents=True)
    duckdb_path = tmp_path / (name + ".duckdb")
    toml = extra_toml + "[output]\nduckdb_path = " + json.dumps(str(duckdb_path)) + "\n"
    (w / "factpull.toml").write_text(toml, encoding="utf-8")
    return w


def test_bad_arguments_return_3_and_run_no_dmt(tmp_path, monkeypatch, capsys):
    script, log_path = _make_fake_dmt(tmp_path)
    monkeypatch.setenv("FACTPULL_DMT", str(script))
    w = _make_workspace(tmp_path, "w")
    (w / "sources" / "t.csv").write_text("id,name\n1,Ada\n2,Bob\n", encoding="utf-8")
    monkeypatch.chdir(str(w))
    capsys.readouterr()

    for argv in (["build", "--workspace"], ["build", "extra"], ["build", "--bogus"]):
        code = build_task.main(list(argv))
        out, err = capsys.readouterr()
        assert code == 3, (argv, code, out, err)
        assert out == "", (argv, out)
        assert any(line.startswith("factpull: ") for line in err.splitlines()), (argv, err)

    assert _dmt_log_text(log_path) == ""


def test_model_auth_failure_returns_1(tmp_path, monkeypatch, capsys):
    script, log_path = _make_fake_dmt(tmp_path)
    monkeypatch.setenv("FACTPULL_DMT", str(script))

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

    w = _make_workspace(tmp_path, "w2", extra_toml='[model]\nprovider = "anthropic"\n\n')
    (w / "sources" / "standup.vtt").write_text(
        "WEBVTT\n\n00:00:01.000 --> 00:00:02.000\n<v Ada>We ship Friday.\n", encoding="utf-8"
    )
    monkeypatch.chdir(str(tmp_path))
    capsys.readouterr()

    code = build_task.main(["build", "--workspace", str(w)])
    out, err = capsys.readouterr()
    assert code == 1, (code, out, err)
    assert "factpull: model call failed (auth): " in err, err
    assert _dmt_log_text(log_path) == ""