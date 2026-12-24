# hotdocs-criterion: sha256:81ecfb0e1a4859ecde0ec20ac11f8f05eec490f2ffbadf05e7a908b6231daacb
import os
import stat
import sys

import build_task


def _write_exec(path, text):
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)
    mode = os.stat(path).st_mode
    os.chmod(path, mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)


def _make_fake_dmt(tmp_path):
    log_path = str(tmp_path / "dmt.log")
    template = str(tmp_path / "template.duckdb")
    script = str(tmp_path / "fake_dmt.py")
    src = (
        "#!" + sys.executable + "\n"
        "import os, re, shutil, sys\n"
        "LOG = " + repr(log_path) + "\n"
        "TEMPLATE = " + repr(template) + "\n"
        "arg = sys.argv[1] if len(sys.argv) > 1 else ''\n"
        "with open(LOG, 'a', encoding='utf-8') as f:\n"
        "    f.write(arg + '\\n')\n"
        "if arg == 'apply' and os.path.exists(TEMPLATE) and os.path.exists('profiles.yml'):\n"
        "    with open('profiles.yml', encoding='utf-8') as f:\n"
        "        for line in f:\n"
        "            m = re.match(r'^\\s*path:\\s*(.+?)\\s*$', line)\n"
        "            if m:\n"
        "                p = m.group(1)\n"
        "                if len(p) >= 2 and p[0] == p[-1] and p[0] in ('\"', \"'\"):\n"
        "                    p = p[1:-1]\n"
        "                shutil.copyfile(TEMPLATE, p)\n"
        "                break\n"
        "if arg == 'test':\n"
        "    print('Tests: 1 passed, 0 failed, 0errored'.replace('0errored', '0 errored'))\n"
        "sys.exit(0)\n"
    )
    _write_exec(script, src)
    return script, log_path


def _log_empty(log_path):
    if not os.path.exists(log_path):
        return True
    with open(log_path, encoding="utf-8") as f:
        return f.read() == ""


def _make_workspace(tmp_path, extra_toml=""):
    w = tmp_path / "w"
    (w / "sources").mkdir(parents=True)
    duckdb_path = str(tmp_path / "factpull.duckdb")
    toml = (
        "[sources]\n"
        "paths = [\"sources\"]\n"
        "\n"
        + extra_toml
        + "[output]\n"
        "duckdb_path = " + '"' + duckdb_path.replace("\\", "\\\\") + '"' + "\n"
    )
    (w / "factpull.toml").write_text(toml, encoding="utf-8")
    return w


def test_bad_arguments_return_3_without_running_dmt(tmp_path, monkeypatch, capsys):
    dmt, log_path = _make_fake_dmt(tmp_path)
    monkeypatch.setenv("FACTPULL_DMT", dmt)
    w = _make_workspace(tmp_path)
    (w / "sources" / "t.csv").write_text("id,name\n1,Ada\n2,Bo\n", encoding="utf-8")

    for argv in (["build", "--workspace"], ["build", "extra"], ["build", "--bogus"]):
        capsys.readouterr()
        code = build_task.main(list(argv))
        out, err = capsys.readouterr()
        assert code == 3, (argv, code, out, err)
        assert out == "", (argv, out)
        assert any(line.startswith("factpull: ") for line in err.splitlines()), (argv, err)
        assert _log_empty(log_path), argv


def test_model_auth_failure_returns_1(tmp_path, monkeypatch, capsys):
    dmt, log_path = _make_fake_dmt(tmp_path)
    monkeypatch.setenv("FACTPULL_DMT", dmt)
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)

    claude = str(tmp_path / "fake_claude.sh")
    reply = '{"type": "result", "is_error": true, "result": "Please run /login"}'
    _write_exec(
        claude,
        "#!/bin/sh\n"
        "cat > /dev/null 2>&1 || true\n"
        "printf '%s\\n' " + "'" + reply + "'" + "\n"
        "exit 1\n",
    )
    monkeypatch.setenv("FACTPULL_CLAUDE", claude)

    w = _make_workspace(tmp_path, extra_toml="[model]\nprovider = \"anthropic\"\n\n")
    (w / "sources" / "standup.vtt").write_text(
        "WEBVTT\n\n00:00:01.000 --> 00:00:02.000\n<v Ada>We ship Friday.\n",
        encoding="utf-8",
    )

    capsys.readouterr()
    code = build_task.main(["build", "--workspace", str(w)])
    out, err = capsys.readouterr()
    assert code == 1, (code, out, err)
    assert "factpull: model call failed (auth): " in err, err
    assert _log_empty(log_path)