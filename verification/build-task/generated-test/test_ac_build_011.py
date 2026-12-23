# hotdocs-criterion: sha256:c45c360ee9ef49ba6e9b37a918f7e10c6e2ea4700025af12e19fbcbaedf9ea1e
import json
import os
import stat
import sys

import build_task


def _write_fake_dmt(tmp_path, log_path):
    script_path = tmp_path / "fake_dmt.py"
    template = str(tmp_path / "template.duckdb")
    src = (
        "#!" + sys.executable + "\n"
        "import os\n"
        "import shutil\n"
        "import sys\n"
        "LOG = " + repr(str(log_path)) + "\n"
        "TEMPLATE = " + repr(template) + "\n"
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
        "                    v = s[len('path:'):].strip()\n"
        "                    if len(v) >= 2 and v[0] == v[-1] and v[0] in ('\"', \"'\"):\n"
        "                        v = v[1:-1]\n"
        "                    target = v\n"
        "                    break\n"
        "    if target:\n"
        "        shutil.copyfile(TEMPLATE, target)\n"
        "if arg == 'plan':\n"
        "    os.makedirs('target', exist_ok=True)\n"
        "    with open(os.path.join('target', 'plan.json'), 'w', encoding='utf-8') as f:\n"
        "        f.write('{\"steps\": []}')\n"
        "if arg == 'test':\n"
        "    print('Tests: 1 passed, 0 failed, 0 errored')\n"
        "sys.exit(0)\n"
    )
    script_path.write_text(src, encoding="utf-8")
    mode = os.stat(script_path).st_mode
    os.chmod(script_path, mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return script_path


def test_ac_build_011_invalid_json_returns_3_and_runs_no_dmt(tmp_path, monkeypatch, capsys):
    w = tmp_path / "w"
    sources = w / "sources"
    sources.mkdir(parents=True)
    (sources / "t.csv").write_text("id\n1\n", encoding="utf-8")
    (sources / "bad.json").write_text("{\"a\": }", encoding="utf-8")

    duckdb_path = str(tmp_path / "out.duckdb")
    toml_text = (
        "[model]\n"
        "provider = \"none\"\n"
        "\n"
        "[output]\n"
        "duckdb_path = " + json.dumps(duckdb_path) + "\n"
    )
    (w / "factpull.toml").write_text(toml_text, encoding="utf-8")

    log_path = tmp_path / "dmt.log"
    fake = _write_fake_dmt(tmp_path, log_path)
    monkeypatch.setenv("FACTPULL_DMT", str(fake))

    rc = build_task.main(["build", "--workspace", str(w)])
    captured = capsys.readouterr()

    assert rc == 3
    assert captured.err.startswith("factpull: "), captured.err
    assert "invalid JSON" in captured.err, captured.err

    log_text = log_path.read_text(encoding="utf-8") if log_path.exists() else ""
    assert log_text == ""