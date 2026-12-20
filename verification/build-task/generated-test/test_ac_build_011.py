# hotdocs-criterion: sha256:8f1078004d956fa98132872c03dd3f6c6c584742b29e2eb33c9ea95e6a91c7b4
import os
import stat
import sys

import build_task


def _write_fake_dmt(tmp_path, log_path):
    script = tmp_path / "fake_dmt.py"
    source = (
        "#!" + sys.executable + "\n"
        "import sys\n"
        "LOG = " + repr(str(log_path)) + "\n"
        "arg = sys.argv[1] if len(sys.argv) > 1 else ''\n"
        "with open(LOG, 'a', encoding='utf-8') as f:\n"
        "    f.write(arg + '\\n')\n"
        "if arg == 'test':\n"
        "    print(" + repr("Tests: 1 passed, 0 failed, 0 errored") + ")\n"
        "sys.exit(0)\n"
    )
    script.write_text(source, encoding="utf-8")
    mode = os.stat(script).st_mode
    os.chmod(script, mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return script


def test_ac_build_011_invalid_json_returns_3_and_runs_no_dmt(tmp_path, monkeypatch, capsys):
    workspace = tmp_path / "ws"
    workspace.mkdir()
    sources = workspace / "sources"
    sources.mkdir()
    (sources / "t.csv").write_text("id\n1\n", encoding="utf-8")
    (sources / "bad.json").write_text("{\"a\": }", encoding="utf-8")

    duckdb_path = tmp_path / "out.duckdb"
    toml_text = (
        "[model]\n"
        "provider = \"none\"\n"
        "\n"
        "[output]\n"
        "duckdb_path = " + repr(str(duckdb_path)).replace("'", "\"") + "\n"
    )
    (workspace / "factpull.toml").write_text(toml_text, encoding="utf-8")

    log_path = tmp_path / "dmt.log"
    fake_dmt = _write_fake_dmt(tmp_path, log_path)
    monkeypatch.setenv("FACTPULL_DMT", str(fake_dmt))

    repo_root = tmp_path / "repo"
    repo_root.mkdir()

    code = build_task.main(
        ["build", "--workspace", str(workspace)], repo_root=str(repo_root)
    )
    captured = capsys.readouterr()

    assert code == 3
    assert captured.err.startswith("factpull: "), captured.err
    assert "invalid JSON" in captured.err, captured.err

    log_text = log_path.read_text(encoding="utf-8") if log_path.exists() else ""
    assert log_text == ""