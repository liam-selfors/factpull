# hotdocs-criterion: sha256:b8cfd664a02c6bf50c3420ca58a7c72714c7863d3721d7d8b949cb2f5ad94e69
import json
import os
import stat
import sys

import build_task


def _write_fake_dmt(tmp_path, log_path):
    template = str(tmp_path / "template.duckdb")
    script = tmp_path / "fake_dmt.py"
    source = (
        "#!" + sys.executable + "\n"
        "import os\n"
        "import shutil\n"
        "import sys\n"
        "LOG = " + repr(str(log_path)) + "\n"
        "TEMPLATE = " + repr(template) + "\n"
        "arg = sys.argv[1] if len(sys.argv) > 1 else ''\n"
        "with open(LOG, 'a', encoding='utf-8') as fh:\n"
        "    fh.write(arg + '\\n')\n"
        "if arg == 'apply' and os.path.exists(TEMPLATE):\n"
        "    target = None\n"
        "    if os.path.exists('profiles.yml'):\n"
        "        with open('profiles.yml', encoding='utf-8') as fh:\n"
        "            for line in fh:\n"
        "                s = line.strip()\n"
        "                if s.startswith('path:'):\n"
        "                    target = s[len('path:'):].strip().strip(\"'\").strip('\"')\n"
        "                    break\n"
        "    if target:\n"
        "        shutil.copyfile(TEMPLATE, target)\n"
        "if arg == 'plan':\n"
        "    os.makedirs('target', exist_ok=True)\n"
        "    with open(os.path.join('target', 'plan.json'), 'w', encoding='utf-8') as fh:\n"
        "        fh.write('{\"steps\": []}')\n"
        "if arg == 'test':\n"
        "    print('Tests: 1 passed, 0 failed, 0 errored')\n"
        "sys.exit(0)\n"
    )
    script.write_text(source, encoding="utf-8")
    script.chmod(script.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return script


def test_ac_build_011_invalid_json_stops_before_dmt(tmp_path, monkeypatch, capsys):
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
    script = _write_fake_dmt(tmp_path, log_path)
    monkeypatch.setenv("FACTPULL_DMT", str(script))

    rc = build_task.main(["build", "--workspace", str(workspace)])
    captured = capsys.readouterr()

    assert rc == 3
    assert captured.err.startswith("factpull: ")
    assert "invalid JSON" in captured.err

    log_text = log_path.read_text(encoding="utf-8") if log_path.exists() else ""
    assert log_text == ""