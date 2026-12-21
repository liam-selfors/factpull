# hotdocs-criterion: sha256:129bdee86127e022f6a352815033e3214e920dc998f9590d18312571dbdf14ea
import os
import stat
import sys

import build_task


def _write_fake_dmt(tmp_path):
    log_path = tmp_path / "dmt.log"
    template_path = tmp_path / "template.duckdb"
    script_path = tmp_path / "fake_dmt.py"
    source = (
        "#!" + sys.executable + "\n"
        "import os\n"
        "import shutil\n"
        "import sys\n"
        "LOG = " + repr(str(log_path)) + "\n"
        "TEMPLATE = " + repr(str(template_path)) + "\n"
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
    return script_path, log_path


def _make_workspace(tmp_path):
    w = tmp_path / "ws"
    sources = w / "sources"
    sources.mkdir(parents=True)
    duckdb_path = tmp_path / "out.duckdb"
    toml = (
        "[model]\n"
        "provider = " + repr("none") + "\n"
        "\n"
        "[output]\n"
        "duckdb_path = " + repr(str(duckdb_path)) + "\n"
    )
    (w / "factpull.toml").write_text(toml, encoding="utf-8")
    (sources / "t.csv").write_text("id\n1\n", encoding="utf-8")
    (sources / "bad.json").write_text("{\"a\": }", encoding="utf-8")
    return w


def test_ac_build_011_invalid_json_returns_3(tmp_path, monkeypatch, capsys):
    script_path, log_path = _write_fake_dmt(tmp_path)
    monkeypatch.setenv("FACTPULL_DMT", str(script_path))
    w = _make_workspace(tmp_path)

    rc = build_task.main(["build", "--workspace", str(w)])

    captured = capsys.readouterr()
    assert rc == 3
    assert captured.err.startswith("factpull: "), captured.err
    assert "invalid JSON" in captured.err, captured.err
    if log_path.exists():
        assert log_path.read_text(encoding="utf-8") == ""