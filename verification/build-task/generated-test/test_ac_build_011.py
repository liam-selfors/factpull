# hotdocs-criterion: sha256:601c3f9576526a47508a6fc0857a437c6a7ea4eb25d39beb3659d4e6f38a1de8
import json
import os
import stat
import sys

import build_task


def _write_fake_dmt(tmp_path, log_path):
    template = str(tmp_path / "template.duckdb")
    script = (
        "#!" + sys.executable + "\n"
        "import os\n"
        "import re\n"
        "import shutil\n"
        "import sys\n"
        "LOG = " + repr(str(log_path)) + "\n"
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
    path = tmp_path / "fake_dmt"
    path.write_text(script, encoding="utf-8")
    path.chmod(path.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return path


def test_ac_build_011_invalid_json_returns_3_before_dmt(tmp_path, monkeypatch, capsys):
    workspace = tmp_path / "ws"
    sources = workspace / "sources"
    sources.mkdir(parents=True)
    (sources / "t.csv").write_text("id\n1\n", encoding="utf-8")
    (sources / "bad.json").write_text("{\"a\": }", encoding="utf-8")

    duckdb_path = str(tmp_path / "out.duckdb")
    toml = (
        "[model]\n"
        "provider = \"none\"\n"
        "\n"
        "[output]\n"
        "duckdb_path = " + json.dumps(duckdb_path) + "\n"
    )
    (workspace / "factpull.toml").write_text(toml, encoding="utf-8")

    log_path = tmp_path / "dmt.log"
    log_path.write_text("", encoding="utf-8")
    dmt = _write_fake_dmt(tmp_path, log_path)
    monkeypatch.setenv("FACTPULL_DMT", str(dmt))

    repo_root = tmp_path / "repo"
    repo_root.mkdir()

    code = build_task.main(
        ["build", "--workspace", str(workspace)], repo_root=str(repo_root)
    )
    captured = capsys.readouterr()

    assert code == 3
    assert captured.err.startswith("factpull: "), captured.err
    assert "invalid JSON" in captured.err, captured.err
    assert log_path.read_text(encoding="utf-8") == ""