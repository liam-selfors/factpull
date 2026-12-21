# hotdocs-criterion: sha256:307611a1e8764772b14cac4cc79abd99c3836b2e9202d7d9b403ebbc3f2eb784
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
        "if arg == 'test':\n"
        "    print(" + repr("Tests: 1 passed, 0 failed, 0 errored") + ")\n"
        "sys.exit(0)\n"
    )
    script.write_text(source, encoding="utf-8")
    script.chmod(script.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return script


def _make_workspace(tmp_path):
    w = tmp_path / "ws"
    sources = w / "sources"
    sources.mkdir(parents=True)
    duckdb_path = tmp_path / "out.duckdb"
    toml = (
        "[model]\n"
        "provider = \"none\"\n"
        "\n"
        "[output]\n"
        "duckdb_path = " + repr(str(duckdb_path)).replace("'", "\"") + "\n"
    )
    # Use a TOML literal string to avoid escaping issues with backslashes.
    toml = (
        "[model]\n"
        "provider = \"none\"\n"
        "\n"
        "[output]\n"
        "duckdb_path = '" + str(duckdb_path) + "'\n"
    )
    (w / "factpull.toml").write_text(toml, encoding="utf-8")
    (sources / "t.csv").write_text("id\n1\n", encoding="utf-8")
    (sources / "bad.json").write_text("{\"a\": }", encoding="utf-8")
    return w


def test_ac_build_011_invalid_json_returns_3_without_running_dmt(tmp_path, monkeypatch, capsys):
    log_path = tmp_path / "dmt.log"
    fake_dmt = _write_fake_dmt(tmp_path, log_path)
    monkeypatch.setenv(build_task.DMT_ENV, str(fake_dmt))
    monkeypatch.setenv("FACTPULL_DMT", str(fake_dmt))

    w = _make_workspace(tmp_path)

    code = build_task.main(["build", "--workspace", str(w)])
    captured = capsys.readouterr()

    assert code == 3
    assert captured.err.startswith("factpull: "), captured.err
    assert "invalid JSON" in captured.err, captured.err

    log_text = log_path.read_text(encoding="utf-8") if os.path.exists(log_path) else ""
    assert log_text == ""