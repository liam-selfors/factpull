# hotdocs-criterion: sha256:d46d25721b3ed78c6bffed6c056883dbe1f118ef2fd7fc33e93b1f76e79869f7
import os
import stat
import sys

import build_task


def _write_fake_dmt(tmp_path, log_path):
    script = tmp_path / "fake_dmt.py"
    text = (
        "#!" + sys.executable + "\n"
        + "import sys\n"
        + "with open(" + repr(str(log_path)) + ", 'a') as f:\n"
        + "    f.write(sys.argv[1] + '\\n')\n"
        + "if sys.argv[1] == 'test':\n"
        + "    print(" + repr("Tests: 1 passed, 0 failed, 0 errored") + ")\n"
        + "sys.exit(0)\n"
    )
    script.write_text(text, encoding="utf-8")
    mode = os.stat(script).st_mode
    os.chmod(script, mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return script


def test_ac_build_011_invalid_json_returns_3_before_dmt(tmp_path, monkeypatch, capsys):
    log_path = tmp_path / "dmt.log"
    log_path.write_text("", encoding="utf-8")
    fake_dmt = _write_fake_dmt(tmp_path, log_path)
    monkeypatch.setenv(build_task.DMT_ENV, str(fake_dmt))

    w = tmp_path / "ws"
    sources = w / "sources"
    sources.mkdir(parents=True)
    duckdb_path = tmp_path / "out.duckdb"
    config_text = (
        "[model]\n"
        + "provider = " + repr("none") + "\n"
        + "\n"
        + "[output]\n"
        + "duckdb_path = " + repr(str(duckdb_path)) + "\n"
    )
    (w / "factpull.toml").write_text(config_text, encoding="utf-8")
    (sources / "t.csv").write_text("id\n1\n", encoding="utf-8")
    (sources / "bad.json").write_text("{\"a\": }", encoding="utf-8")

    # A repo_root without a gen/ directory: every dependency comes from the tool root.
    repo_root = tmp_path / "repo_root"
    repo_root.mkdir()

    code = build_task.main(["build", "--workspace", str(w)], repo_root=str(repo_root))
    captured = capsys.readouterr()

    assert code == 3
    assert captured.err.startswith("factpull: ")
    assert "invalid JSON" in captured.err
    assert log_path.read_text(encoding="utf-8") == ""