# hotdocs-criterion: sha256:d54ff2d0b28bda7ce42545cfd638ad980cfc72ed371b65546256f228f33159bc
import json
import os
import stat
import sys

import build_task


def _write_fake_dmt(tmp_path, log_path):
    script = tmp_path / "fake_dmt.py"
    source = (
        "#!" + sys.executable + "\n"
        "import sys\n"
        "log_path = " + repr(str(log_path)) + "\n"
        "arg = sys.argv[1] if len(sys.argv) > 1 else ''\n"
        "with open(log_path, 'a', encoding='utf-8') as fh:\n"
        "    fh.write(arg + '\\n')\n"
        "if arg == " + repr("test") + ":\n"
        "    print(" + repr("Tests: 1 passed, 0 failed, 0 errored") + ")\n"
        "sys.exit(0)\n"
    )
    script.write_text(source, encoding="utf-8")
    mode = os.stat(script).st_mode
    os.chmod(script, mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return script


def test_ac_build_011_invalid_json_tree_source_returns_3(tmp_path, monkeypatch, capsys):
    workspace = tmp_path / "ws"
    sources = workspace / "sources"
    sources.mkdir(parents=True)
    (sources / "t.csv").write_text("id\n1\n", encoding="utf-8")
    (sources / "bad.json").write_text("{\"a\": }", encoding="utf-8")

    duckdb_path = tmp_path / "out.duckdb"
    toml_text = (
        "[model]\n"
        "provider = \"none\"\n"
        "\n"
        "[output]\n"
        "duckdb_path = " + json.dumps(duckdb_path.as_posix()) + "\n"
    )
    (workspace / "factpull.toml").write_text(toml_text, encoding="utf-8")

    log_path = tmp_path / "dmt.log"
    log_path.write_text("", encoding="utf-8")
    fake_dmt = _write_fake_dmt(tmp_path, log_path)
    monkeypatch.setenv(build_task.DMT_ENV, str(fake_dmt))
    monkeypatch.setenv("FACTPULL_DMT", str(fake_dmt))

    empty_repo_root = tmp_path / "repo_root"
    empty_repo_root.mkdir()

    code = build_task.main(
        ["build", "--workspace", str(workspace)], repo_root=str(empty_repo_root)
    )
    captured = capsys.readouterr()

    assert code == 3
    assert captured.err.startswith("factpull: "), captured.err
    assert "invalid JSON" in captured.err, captured.err

    log_text = log_path.read_text(encoding="utf-8") if log_path.exists() else ""
    assert log_text == ""