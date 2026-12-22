# hotdocs-criterion: sha256:0ababbb140ec90ffa56df74c854844feb1e3345e56fba095931fd9bca01deee3
import os
import sys
import stat

import pytest

import build_task


def make_executable(path, source):
    with open(path, "w", encoding="utf-8") as f:
        f.write(source)
    mode = os.stat(path).st_mode
    os.chmod(path, mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)


def make_fake_dmt(tmp_path):
    log_path = str(tmp_path / "dmt.log")
    template = str(tmp_path / "template.duckdb")
    script = str(tmp_path / "fake_dmt.py")
    source = (
        "#!" + sys.executable + "\n"
        "import os\n"
        "import shutil\n"
        "import sys\n"
        "LOG = " + repr(log_path) + "\n"
        "TEMPLATE = " + repr(template) + "\n"
        "arg = sys.argv[1] if len(sys.argv) > 1 else ''\n"
        "with open(LOG, 'a', encoding='utf-8') as f:\n"
        "    f.write(arg + '\\n')\n"
        "if arg == 'apply' and os.path.exists(TEMPLATE):\n"
        "    target = None\n"
        "    if os.path.exists('profiles.yml'):\n"
        "        with open('profiles.yml', encoding='utf-8') as f:\n"
        "            for line in f:\n"
        "                s = line.strip()\n"
        "                if s.startswith('path:'):\n"
        "                    v = s[len('path:'):].strip()\n"
        "                    if len(v) >= 2 and v[0] == v[-1] and v[0] in ('\"', \"'\"):\n"
        "                        v = v[1:-1]\n"
        "                    target = v\n"
        "                    break\n"
        "    if target:\n"
        "        shutil.copyfile(TEMPLATE, target)\n"
        "if arg == 'test':\n"
        "    print('Tests: 1 passed, 0 failed, 0errored'.replace('0errored', '0 errored'))\n"
        "sys.exit(0)\n"
    )
    make_executable(script, source)
    return script, log_path


def dmt_log_text(log_path):
    if not os.path.exists(log_path):
        return ""
    with open(log_path, encoding="utf-8") as f:
        return f.read()


def write_toml(workspace, duckdb_path, extra=""):
    text = extra + "[output]\nduckdb_path = '" + duckdb_path + "'\n"
    with open(os.path.join(workspace, "factpull.toml"), "w", encoding="utf-8") as f:
        f.write(text)


@pytest.mark.parametrize(
    "argv",
    [["build", "--workspace"], ["build", "extra"], ["build", "--bogus"]],
)
def test_bad_arguments_return_3(tmp_path, monkeypatch, capsys, argv):
    workspace = tmp_path / "w"
    (workspace / "sources").mkdir(parents=True)
    write_toml(str(workspace), str(tmp_path / "factpull.duckdb"))
    with open(workspace / "sources" / "t.csv", "w", encoding="utf-8") as f:
        f.write("id,name\n1,Ada\n2,Bob\n")

    dmt, log_path = make_fake_dmt(tmp_path)
    monkeypatch.setenv("FACTPULL_DMT", dmt)
    repo_root = tmp_path / "repo"
    repo_root.mkdir()
    monkeypatch.chdir(str(workspace))

    code = build_task.main(list(argv), repo_root=str(repo_root))
    captured = capsys.readouterr()

    assert code == 3
    assert captured.out == ""
    assert any(line.startswith("factpull: ") for line in captured.err.splitlines()), captured.err
    assert dmt_log_text(log_path) == ""


def test_model_call_auth_failure_returns_1(tmp_path, monkeypatch, capsys):
    workspace = tmp_path / "w"
    (workspace / "sources").mkdir(parents=True)
    write_toml(
        str(workspace),
        str(tmp_path / "factpull.duckdb"),
        extra='[model]\nprovider = "anthropic"\n\n',
    )
    with open(workspace / "sources" / "standup.vtt", "wb") as f:
        f.write(
            "WEBVTT\n\n00:00:01.000 --> 00:00:02.000\n<v Ada>We ship Friday.\n".encode("utf-8")
        )

    dmt, log_path = make_fake_dmt(tmp_path)
    monkeypatch.setenv("FACTPULL_DMT", dmt)

    claude = str(tmp_path / "fake_claude.py")
    reply = '{"type": "result", "is_error": true, "result": "Please run /login"}'
    claude_source = (
        "#!" + sys.executable + "\n"
        "import sys\n"
        "sys.stdout.write(" + repr(reply) + " + '\\n')\n"
        "sys.stdout.flush()\n"
        "sys.exit(1)\n"
    )
    make_executable(claude, claude_source)
    monkeypatch.setenv("FACTPULL_CLAUDE", claude)
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)

    repo_root = tmp_path / "repo"
    repo_root.mkdir()

    code = build_task.main(["build", "--workspace", str(workspace)], repo_root=str(repo_root))
    captured = capsys.readouterr()

    assert code == 1
    assert "factpull: model call failed (auth): " in captured.err, captured.err
    assert dmt_log_text(log_path) == ""