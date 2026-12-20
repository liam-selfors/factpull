# hotdocs-criterion: sha256:649025eca62160db6a70892aed47342fa35085e7f5bd5120c0a1417578e5cb26
import os
import stat
import sys
from pathlib import Path

import build_task


def make_executable(path, source):
    path.write_text(source, encoding="utf-8")
    path.chmod(path.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)


def make_fake_dmt(tmp_path):
    log = tmp_path / "dmt.log"
    log.write_text("", encoding="utf-8")
    script = tmp_path / "fake_dmt.py"
    source = (
        "#!" + sys.executable + "\n"
        "import sys\n"
        "arg = sys.argv[1] if len(sys.argv) > 1 else ''\n"
        "with open(" + repr(str(log)) + ", 'a', encoding='utf-8') as f:\n"
        "    f.write(arg + '\\n')\n"
        "if arg == 'test':\n"
        "    print(" + repr("Tests: 1 passed, 0 failed, 0 errored") + ")\n"
        "sys.exit(0)\n"
    )
    make_executable(script, source)
    return script, log


def make_workspace(tmp_path, extra_toml=""):
    w = tmp_path / "w"
    (w / "sources").mkdir(parents=True)
    duckdb_path = tmp_path / "out.duckdb"
    text = extra_toml + "[output]\nduckdb_path = " + repr(str(duckdb_path)) + "\n"
    (w / "factpull.toml").write_text(text, encoding="utf-8")
    return w


def has_factpull_line(text):
    return any(line.startswith("factpull: ") for line in text.splitlines())


def test_bad_arguments_return_3_without_running_dmt(tmp_path, monkeypatch, capsys):
    dmt, log = make_fake_dmt(tmp_path)
    monkeypatch.setenv("FACTPULL_DMT", str(dmt))
    w = make_workspace(tmp_path)
    (w / "sources" / "t.csv").write_text("id,name\n1,Ada\n2,Bob\n", encoding="utf-8")
    monkeypatch.chdir(w)
    capsys.readouterr()

    for argv in (["build", "--workspace"], ["build", "extra"], ["build", "--bogus"]):
        code = build_task.main(argv)
        out, err = capsys.readouterr()
        assert code == 3, (argv, code, out, err)
        assert out == "", (argv, out)
        assert has_factpull_line(err), (argv, err)

    assert log.read_text(encoding="utf-8") == ""


def test_model_auth_failure_returns_1_without_running_dmt(tmp_path, monkeypatch, capsys):
    dmt, log = make_fake_dmt(tmp_path)
    monkeypatch.setenv("FACTPULL_DMT", str(dmt))

    claude = tmp_path / "fake_claude.py"
    reply = '{"type": "result", "is_error": true, "result": "Please run /login"}'
    source = (
        "#!" + sys.executable + "\n"
        "import sys\n"
        "sys.stdout.write(" + repr(reply + "\n") + ")\n"
        "sys.stdout.flush()\n"
        "sys.exit(1)\n"
    )
    make_executable(claude, source)
    monkeypatch.setenv("FACTPULL_CLAUDE", str(claude))
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)

    w = make_workspace(tmp_path, '[model]\nprovider = "anthropic"\n\n')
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
    assert log.read_text(encoding="utf-8") == ""