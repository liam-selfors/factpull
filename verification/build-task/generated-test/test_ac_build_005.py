# hotdocs-criterion: sha256:27a10f01faac3e84e2adc43872704411888fb2a5db216fa99b7088c68cf64644
import json
import os
import stat
import sys

import build_task


def _make_executable(path, text):
    path.write_text(text, encoding="utf-8")
    os.chmod(str(path), os.stat(str(path)).st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)


def _write_fake_dmt(tmp_path):
    log = tmp_path / "dmt.log"
    template = tmp_path / "template.duckdb"
    script = tmp_path / "fake_dmt"
    src = (
        "#!" + sys.executable + "\n"
        "import os\n"
        "import shutil\n"
        "import sys\n"
        "LOG = " + repr(str(log)) + "\n"
        "TEMPLATE = " + repr(str(template)) + "\n"
        "args = sys.argv[1:]\n"
        "with open(LOG, 'a', encoding='utf-8') as f:\n"
        "    f.write((args[0] if args else '') + '\\n')\n"
        "if args and args[0] == 'apply' and os.path.exists(TEMPLATE):\n"
        "    target = None\n"
        "    if os.path.exists('profiles.yml'):\n"
        "        with open('profiles.yml', encoding='utf-8') as f:\n"
        "            for line in f:\n"
        "                s = line.strip()\n"
        "                if s.startswith('path:'):\n"
        "                    target = s[len('path:'):].strip().strip('\"').strip(\"'\")\n"
        "    if target:\n"
        "        shutil.copyfile(TEMPLATE, target)\n"
        "if args and args[0] == 'test':\n"
        "    print('Tests: 1 passed, 0 failed, 0 errored')\n"
        "sys.exit(0)\n"
    )
    _make_executable(script, src)
    return script, log


def _dmt_log_empty(log):
    return (not log.exists()) or log.read_text(encoding="utf-8") == ""


def _repo_root(tmp_path):
    root = tmp_path / "repo"
    root.mkdir(exist_ok=True)
    return str(root)


def test_bad_arguments_return_3(tmp_path, monkeypatch, capsys):
    script, log = _write_fake_dmt(tmp_path)
    monkeypatch.setenv("FACTPULL_DMT", str(script))

    w = tmp_path / "w"
    (w / "sources").mkdir(parents=True)
    toml = "[output]\nduckdb_path = " + json.dumps(str(tmp_path / "out.duckdb")) + "\n"
    (w / "factpull.toml").write_text(toml, encoding="utf-8")
    (w / "sources" / "t.csv").write_text("id,name\n1,Ada\n2,Bob\n", encoding="utf-8")

    monkeypatch.chdir(str(w))
    repo_root = _repo_root(tmp_path)
    capsys.readouterr()

    for argv in (["build", "--workspace"], ["build", "extra"], ["build", "--bogus"]):
        code = build_task.main(argv, repo_root=repo_root)
        out, err = capsys.readouterr()
        assert code == 3, (argv, code, out, err)
        assert out == "", (argv, out)
        assert any(line.startswith("factpull: ") for line in err.splitlines()), (argv, err)
        assert _dmt_log_empty(log), (argv, log.read_text(encoding="utf-8"))


def test_model_auth_failure_returns_1(tmp_path, monkeypatch, capsys):
    script, log = _write_fake_dmt(tmp_path)
    monkeypatch.setenv("FACTPULL_DMT", str(script))
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)

    claude = tmp_path / "fake_claude"
    reply = '{"type": "result", "is_error": true, "result": "Please run /login"}'
    claude_src = (
        "#!" + sys.executable + "\n"
        "import sys\n"
        "sys.stdout.write(" + repr(reply) + " + '\\n')\n"
        "sys.stdout.flush()\n"
        "sys.exit(1)\n"
    )
    _make_executable(claude, claude_src)
    monkeypatch.setenv("FACTPULL_CLAUDE", str(claude))

    w = tmp_path / "w"
    (w / "sources").mkdir(parents=True)
    toml = (
        "[model]\nprovider = \"anthropic\"\n\n"
        "[output]\nduckdb_path = " + json.dumps(str(tmp_path / "out.duckdb")) + "\n"
    )
    (w / "factpull.toml").write_text(toml, encoding="utf-8")
    (w / "sources" / "standup.vtt").write_text(
        "WEBVTT\n\n00:00:01.000 --> 00:00:02.000\n<v Ada>We ship Friday.\n", encoding="utf-8"
    )

    monkeypatch.chdir(str(tmp_path))
    repo_root = _repo_root(tmp_path)
    capsys.readouterr()

    code = build_task.main(["build", "--workspace", str(w)], repo_root=repo_root)
    out, err = capsys.readouterr()
    assert code == 1, (code, out, err)
    assert "factpull: model call failed (auth): " in err, err
    assert _dmt_log_empty(log), log.read_text(encoding="utf-8")