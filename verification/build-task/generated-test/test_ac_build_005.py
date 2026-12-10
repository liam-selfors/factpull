# hotdocs-criterion: sha256:439a216424d2ceb1444f9bb897bf11d6979dd9993745fc75ef11aff3143b8055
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
    make_executable(script, source)
    return script, log_path


def dmt_log_text(log_path):
    if not log_path.exists():
        return ""
    return log_path.read_text(encoding="utf-8")


def write_config(workspace, duckdb_path, extra=""):
    text = (
        extra
        + "[output]\n"
        + "duckdb_path = " + repr(duckdb_path.as_posix()) + "\n"
    )
    (workspace / "factpull.toml").write_text(text, encoding="utf-8")


@pytest.mark.parametrize(
    "argv_tail",
    [["--workspace"], ["extra"], ["--bogus"]],
)
def test_bad_arguments_return_3(tmp_path, monkeypatch, capsys, argv_tail):
    workspace = tmp_path / "w"
    (workspace / "sources").mkdir(parents=True)
    write_config(workspace, tmp_path / "out.duckdb")
    (workspace / "sources" / "t.csv").write_text("id,name\n1,Ada\n2,Bob\n", encoding="utf-8")

    script, log_path = make_fake_dmt(tmp_path)
    monkeypatch.setenv("FACTPULL_DMT", str(script))
    monkeypatch.chdir(str(workspace))

    capsys.readouterr()
    code = build_task.main(["build"] + argv_tail)
    out, err = capsys.readouterr()

    assert code == 3
    assert out == ""
    assert any(line.startswith("factpull: ") for line in err.splitlines()), err
    assert dmt_log_text(log_path) == ""


def test_model_auth_failure_returns_1(tmp_path, monkeypatch, capsys):
    workspace = tmp_path / "w"
    (workspace / "sources").mkdir(parents=True)
    write_config(
        workspace,
        tmp_path / "out.duckdb",
        extra="[model]\nprovider = " + repr("anthropic") + "\n\n",
    )
    (workspace / "sources" / "standup.vtt").write_text(
        "WEBVTT\n\n00:00:01.000 --> 00:00:02.000\n<v Ada>We ship Friday.\n",
        encoding="utf-8",
    )

    script, log_path = make_fake_dmt(tmp_path)
    monkeypatch.setenv("FACTPULL_DMT", str(script))

    claude = tmp_path / "fake_claude"
    reply = '{"type": "result", "is_error": true, "result": "Please run /login"}'
    claude_source = (
        "#!" + sys.executable + "\n"
        "import sys\n"
        "try:\n"
        "    if not sys.stdin.isatty():\n"
        "        sys.stdin.read()\n"
        "except Exception:\n"
        "    pass\n"
        "sys.stdout.write(" + repr(reply) + " + '\\n')\n"
        "sys.stdout.flush()\n"
        "sys.exit(1)\n"
    )
    make_executable(claude, claude_source)
    monkeypatch.setenv("FACTPULL_CLAUDE", str(claude))
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    monkeypatch.chdir(str(tmp_path))

    capsys.readouterr()
    code = build_task.main(["build", "--workspace", str(workspace)])
    out, err = capsys.readouterr()

    assert code == 1
    assert "factpull: model call failed (auth): " in err, err
    assert dmt_log_text(log_path) == ""