# hotdocs-criterion: sha256:6603ce2dd5306ca31645723f4bbfdaa563553a28b22cfc234e289c97b8d90c55
"""AC-BUILD-011: a table-, tree- or log-reading error (invalid JSON) returns 3,
prints `factpull: <message>` to stderr, and runs no dmt command."""

import json
import os
import stat
import sys

import build_task


def _write_fake_dmt(tmp_path):
    log_path = str(tmp_path / "dmt.log")
    template_path = str(tmp_path / "template.duckdb")
    script_path = tmp_path / "fake_dmt.py"
    source = (
        "#!" + sys.executable + "\n"
        "import os\n"
        "import shutil\n"
        "import sys\n"
        "LOG = " + repr(log_path) + "\n"
        "TEMPLATE = " + repr(template_path) + "\n"
        "arg = sys.argv[1] if len(sys.argv) > 1 else ''\n"
        "with open(LOG, 'a', encoding='utf-8') as f:\n"
        "    f.write(arg + '\\n')\n"
        "if arg == 'apply' and os.path.exists(TEMPLATE):\n"
        "    target = None\n"
        "    if os.path.exists('profiles.yml'):\n"
        "        with open('profiles.yml', encoding='utf-8') as pf:\n"
        "            for line in pf:\n"
        "                s = line.strip()\n"
        "                if s.startswith('path:'):\n"
        "                    target = s[len('path:'):].strip().strip(\"'\").strip('\"')\n"
        "    if target:\n"
        "        shutil.copyfile(TEMPLATE, target)\n"
        "if arg == 'test':\n"
        "    print('Tests: 1 passed, 0 failed, 0 errored')\n"
        "sys.exit(0)\n"
    )
    script_path.write_text(source, encoding="utf-8")
    mode = os.stat(script_path).st_mode
    os.chmod(script_path, mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return str(script_path), log_path


def _make_workspace(tmp_path):
    w = tmp_path / "ws"
    sources = w / "sources"
    sources.mkdir(parents=True)
    (sources / "t.csv").write_text("id\n1\n", encoding="utf-8")
    (sources / "bad.json").write_text('{"a": }', encoding="utf-8")
    duckdb_path = str(tmp_path / "out.duckdb")
    toml = (
        "[sources]\n"
        "paths = [\"sources\"]\n"
        "\n"
        "[model]\n"
        "provider = \"none\"\n"
        "\n"
        "[output]\n"
        "duckdb_path = " + json.dumps(duckdb_path) + "\n"
    )
    (w / "factpull.toml").write_text(toml, encoding="utf-8")
    return str(w)


def test_ac_build_011_invalid_json_returns_3_without_dmt(tmp_path, monkeypatch, capsys):
    dmt_path, log_path = _write_fake_dmt(tmp_path)
    monkeypatch.setenv(build_task.DMT_ENV, dmt_path)
    monkeypatch.setenv("FACTPULL_DMT", dmt_path)
    w = _make_workspace(tmp_path)

    code = build_task.main(["build", "--workspace", w], repo_root=str(tmp_path))

    captured = capsys.readouterr()
    assert code == 3, (code, captured.out, captured.err)
    assert captured.err.startswith("factpull: "), captured.err
    assert "invalid JSON" in captured.err, captured.err

    if os.path.exists(log_path):
        with open(log_path, encoding="utf-8") as f:
            content = f.read()
        assert content == "", content