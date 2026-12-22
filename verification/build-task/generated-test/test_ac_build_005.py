# hotdocs-criterion: sha256:c8b66fa4a9723b8f6c4743b937f4b48ae993ef4a3b9603955a3654078fb21b41
"""AC-BUILD-005 (covers R-BUILD-003): bad arguments return 3, and a failing
model call returns 1 with the model-call error line, with dmt never run."""

import os
import stat
import sys
from pathlib import Path

import pytest

import build_task


def _tool_root():
    gen = next(p for p in Path(build_task.__file__).resolve().parents if p.name == "gen")
    return gen.parent


def _write_executable(path, text):
    path.write_text(text, encoding="utf-8")
    mode = os.stat(str(path)).st_mode
    os.chmod(str(path), mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)


def _make_fake_dmt(tmp_path):
    log_path = tmp_path / "dmt.log"
    template = tmp_path / "template.duckdb"
    script = tmp_path / "fake_dmt.py"
    source = (
        "#!" + sys.executable + "\n"
        "import os\n"
        "import shutil\n"
        "import sys\n"
        "arg = sys.argv[1] if len(sys.argv) > 1 else ''\n"
        "with open(" + repr(str(log_path)) + ", 'a', encoding='utf-8') as fh:\n"
        "    fh.write(arg + '\\n')\n"
        "if arg == 'apply' and os.path.exists(" + repr(str(template)) + "):\n"
        "    target = None\n"
        "    if os.path.exists('profiles.yml'):\n"
        "        with open('profiles.yml', encoding='utf-8') as pf:\n"
        "            for line in pf:\n"
        "                s = line.strip()\n"
        "                if s.startswith('path:'):\n"
        "                    target = s[len('path:'):].strip().strip(\"'\").strip('\"')\n"
        "                    break\n"
        "    if target:\n"
        "        shutil.copyfile(" + repr(str(template)) + ", target)\n"
        "if arg == 'test':\n"
        "    print('Tests: 1 passed, 0 failed, 0 errored')\n"
        "sys.exit(0)\n"
    )
    _write_executable(script, source)
    return script, log_path


def _log_is_empty(log_path):
    return (not log_path.exists()) or log_path.read_text(encoding="utf-8") == ""


def _make_workspace(tmp_path, extra_toml=""):
    w = tmp_path / "w"
    (w / "sources").mkdir(parents=True)
    toml = (
        extra_toml
        + "[output]\n"
        + "duckdb_path = " + repr(str(tmp_path / "out.duckdb")) + "\n"
    )
    (w / "factpull.toml").write_text(toml, encoding="utf-8")
    return w


@pytest.mark.parametrize(
    "argv",
    [["build", "--workspace"], ["build", "extra"], ["build", "--bogus"]],
)
def test_bad_arguments_return_3(tmp_path, monkeypatch, capsys, argv):
    repo = _tool_root()
    monkeypatch.chdir(str(repo))
    script, log_path = _make_fake_dmt(tmp_path)
    monkeypatch.setenv("FACTPULL_DMT", str(script))

    w = _make_workspace(tmp_path)
    (w / "sources" / "t.csv").write_text("id,name\n1,Ada\n2,Bob\n", encoding="utf-8")

    capsys.readouterr()
    rc = build_task.main(list(argv), repo_root=str(repo))
    out, err = capsys.readouterr()

    assert rc == 3
    assert out == ""
    assert any(line.startswith("factpull: ") for line in err.splitlines()), err
    assert _log_is_empty(log_path)


def test_model_call_auth_failure_returns_1(tmp_path, monkeypatch, capsys):
    repo = _tool_root()
    monkeypatch.chdir(str(repo))
    script, log_path = _make_fake_dmt(tmp_path)
    monkeypatch.setenv("FACTPULL_DMT", str(script))

    w = _make_workspace(tmp_path, extra_toml='[model]\nprovider = "anthropic"\n\n')
    (w / "sources" / "standup.vtt").write_text(
        "WEBVTT\n\n00:00:01.000 --> 00:00:02.000\n<v Ada>We ship Friday.\n",
        encoding="utf-8",
    )

    claude = tmp_path / "fake_claude.py"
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
    _write_executable(claude, claude_source)
    monkeypatch.setenv("FACTPULL_CLAUDE", str(claude))

    capsys.readouterr()
    rc = build_task.main(["build", "--workspace", str(w)], repo_root=str(repo))
    out, err = capsys.readouterr()

    assert rc == 1
    assert "factpull: model call failed (auth): " in err, err
    assert _log_is_empty(log_path)