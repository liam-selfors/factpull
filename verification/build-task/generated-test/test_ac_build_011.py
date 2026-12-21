# hotdocs-criterion: sha256:412476b58d074f44e35b8108a1cc40ab4754d94f4af054200af35c0d7f3122da
import os
import stat

import build_task


def _write_fake_dmt(tmp_path):
    log_path = tmp_path / "dmt.log"
    log_path.write_text("", encoding="utf-8")
    script_path = tmp_path / "fake_dmt.sh"
    script = (
        "#!/bin/sh\n"
        + "echo \"$1\" >> " + repr(log_path.as_posix()) + "\n"
        + "if [ \"$1\" = \"test\" ]; then\n"
        + "  echo " + repr("Tests: 1 passed, 0 failed, 0 errored") + "\n"
        + "fi\n"
        + "exit 0\n"
    )
    script_path.write_text(script, encoding="utf-8")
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
        + "provider = " + repr("none") + "\n"
        + "\n"
        + "[output]\n"
        + "duckdb_path = " + repr(duckdb_path.as_posix()) + "\n"
    )
    (w / "factpull.toml").write_text(toml, encoding="utf-8")
    (sources / "t.csv").write_text("id\n1\n", encoding="utf-8")
    (sources / "bad.json").write_text("{\"a\": }", encoding="utf-8")
    return w


def test_ac_build_011_invalid_json_returns_3_without_running_dmt(tmp_path, monkeypatch, capsys):
    script_path, log_path = _write_fake_dmt(tmp_path)
    monkeypatch.setenv(build_task.DMT_ENV, str(script_path))
    w = _make_workspace(tmp_path)

    code = build_task.main(["build", "--workspace", str(w)])
    captured = capsys.readouterr()

    assert code == 3
    assert captured.err.startswith("factpull: "), captured.err
    assert "invalid JSON" in captured.err, captured.err
    log_text = log_path.read_text(encoding="utf-8") if log_path.exists() else ""
    assert log_text == "", log_text