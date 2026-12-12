# hotdocs-criterion: sha256:5fbf2d50497209dfc47e7943d3b3d5538b12b1e07f86941cebcc0fa3a6329cf6
import json
import os
import stat
import sys

import pytest

import build_task


def _make_executable(path, text):
    path.write_text(text, encoding="utf-8")
    mode = os.stat(str(path)).st_mode
    os.chmod(str(path), mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)


def _fake_dmt(tmp_path):
    log = tmp_path / "dmt.log"
    script = tmp_path / "fake_dmt"
    text = (
        "#!" + sys.executable + "\n"
        "import sys\n"
        "with open(" + repr(str(log)) + ", 'a', encoding='utf-8') as f:\n"
        "    f.write((sys.argv[1] if len(sys.argv) > 1 else '') + '\\n')\n"
        "if len(sys.argv) > 1 and sys.argv[1] == 'test':\n"
        "    print(" + repr("Tests: 1 passed, 0 failed, 0 errored") + ")\n"
        "sys.exit(0)\n"
    )
    _make_executable(script, text)
    return script, log


def _log_lines(log):
    if not log.exists():
        return []
    return [line for line in log.read_text(encoding="utf-8").splitlines() if line.strip()]


def _make_workspace(tmp_path, extra_toml=""):
    w = tmp_path / "w"
    (w / "sources").mkdir(parents=True)
    duckdb_path = tmp_path / "out.duckdb"
    toml = "[output]\n" + "duckdb_path = " + repr(str(duckdb_path)) + "\n"
    if extra_toml:
        toml = extra_toml + "\n" + toml
    (w / "factpull.toml").write_text(toml, encoding="utf-8")
    return w


@pytest.mark.parametrize(
    "argv",
    [["build", "--workspace"], ["build", "extra"], ["build", "--bogus"]],
)
def test_bad_arguments_return_3_without_running_dmt(tmp_path, monkeypatch, capsys, argv):
    w = _make_workspace(tmp_path)
    (w / "sources" / "t.csv").write_text("id,name\n1,Ada\n2,Bob\n", encoding="utf-8")
    script, log = _fake_dmt(tmp_path)
    monkeypatch.setenv(build_task.DMT_ENV, str(script))
    monkeypatch.setenv("FACTPULL_DMT", str(script))
    monkeypatch.chdir(str(w))
    repo_root = tmp_path / "repo"
    repo_root.mkdir()

    capsys.readouterr()
    code = build_task.main(list(argv), repo_root=str(repo_root))
    out, err = capsys.readouterr()

    assert code == 3
    assert out == ""
    assert any(line.startswith("factpull: ") for line in err.splitlines()), err
    assert _log_lines(log) == []


def test_model_auth_failure_returns_1_without_running_dmt(tmp_path, monkeypatch, capsys):
    w = _make_workspace(tmp_path, extra_toml="[model]\nprovider = " + repr("anthropic") + "\n")
    (w / "sources" / "standup.vtt").write_text(
        "WEBVTT\n\n00:00:01.000 --> 00:00:02.000\n<v Ada>We ship Friday.\n",
        encoding="utf-8",
    )
    script, log = _fake_dmt(tmp_path)
    monkeypatch.setenv("FACTPULL_DMT", str(script))

    claude = tmp_path / "fake_claude"
    payload = json.dumps({"type": "result", "is_error": True, "result": "Please run /login"})
    claude_text = (
        "#!" + sys.executable + "\n"
        "import sys\n"
        "sys.stdout.write(" + repr(payload) + " + '\\n')\n"
        "sys.stdout.flush()\n"
        "sys.exit(1)\n"
    )
    _make_executable(claude, claude_text)
    monkeypatch.setenv("FACTPULL_CLAUDE", str(claude))

    repo_root = tmp_path / "repo"
    repo_root.mkdir()
    monkeypatch.chdir(str(tmp_path))

    capsys.readouterr()
    code = build_task.main(["build", "--workspace", str(w)], repo_root=str(repo_root))
    out, err = capsys.readouterr()

    assert code == 1
    assert "factpull: model call failed (auth): " in err, err
    assert _log_lines(log) == []