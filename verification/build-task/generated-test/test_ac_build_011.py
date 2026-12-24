# hotdocs-criterion: sha256:47f0eef6e4465961ae1b3facba46d0adff39590c9e73f9a60ab2fd1837d090c4
import os
import stat
import sys

import build_task


def _write_fake_dmt(tmp_path, log_path):
    script = tmp_path / "fake_dmt.py"
    template = tmp_path / "template.duckdb"
    src = (
        "#!" + sys.executable + "\n"
        "import os, re, shutil, sys\n"
        "LOG = " + repr(str(log_path)) + "\n"
        "TEMPLATE = " + repr(str(template)) + "\n"
        "arg = sys.argv[1] if len(sys.argv) > 1 else ''\n"
        "with open(LOG, 'a', encoding='utf-8') as fh:\n"
        "    fh.write(arg + '\\n')\n"
        "if arg == 'apply' and os.path.exists(TEMPLATE) and os.path.exists('profiles.yml'):\n"
        "    text = open('profiles.yml', encoding='utf-8').read()\n"
        "    m = re.search(r'^\\s*path:\\s*(.+?)\\s*$', text, re.M)\n"
        "    if m:\n"
        "        p = m.group(1).strip().strip(\"'\").strip('\"')\n"
        "        shutil.copyfile(TEMPLATE, p)\n"
        "if arg == 'test':\n"
        "    print('Tests: 1 passed, 0 failed, 0errored'.replace('0errored', '0 errored'))\n"
        "sys.exit(0)\n"
    )
    script.write_text(src, encoding="utf-8")
    script.chmod(script.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return script


def test_ac_build_011_invalid_json_returns_3_before_any_dmt(tmp_path, monkeypatch, capsys):
    workspace = tmp_path / "w"
    sources = workspace / "sources"
    sources.mkdir(parents=True)
    (sources / "t.csv").write_text("id\n1\n", encoding="utf-8")
    (sources / "bad.json").write_text("{\"a\": }", encoding="utf-8")

    duckdb_path = tmp_path / "out.duckdb"
    toml = (
        "[sources]\n"
        "paths = [\"sources\"]\n"
        "\n"
        "[model]\n"
        "provider = \"none\"\n"
        "\n"
        "[output]\n"
        "duckdb_path = " + repr(str(duckdb_path)) + "\n"
    )
    (workspace / "factpull.toml").write_text(toml, encoding="utf-8")

    log_path = tmp_path / "dmt.log"
    fake = _write_fake_dmt(tmp_path, log_path)
    monkeypatch.setenv("FACTPULL_DMT", str(fake))
    monkeypatch.chdir(tmp_path)

    code = build_task.main(["build", "--workspace", str(workspace)], repo_root=str(tmp_path))
    captured = capsys.readouterr()

    assert code == 3, (code, captured.out, captured.err)
    assert captured.err.startswith("factpull: "), captured.err
    assert "invalid JSON" in captured.err, captured.err
    log_text = log_path.read_text(encoding="utf-8") if log_path.exists() else ""
    assert log_text == "", log_text