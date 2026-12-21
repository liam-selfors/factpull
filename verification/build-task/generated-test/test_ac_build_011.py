# hotdocs-criterion: sha256:c39cf8d22200a1e0db123e235cce16eff115e73702b83b504d6d84eebf91af91
import os
import stat
import sys

import build_task


def _write_fake_dmt(tmp_path, log_path):
    script = tmp_path / "fake_dmt.py"
    src = (
        "#!" + sys.executable + "\n"
        "import sys\n"
        "log_path = " + repr(str(log_path)) + "\n"
        "arg = sys.argv[1] if len(sys.argv) > 1 else ''\n"
        "with open(log_path, 'a', encoding='utf-8') as f:\n"
        "    f.write(arg + '\\n')\n"
        "if arg == 'test':\n"
        "    print('Tests: 1 passed, 0 failed, 0 errored')\n"
        "sys.exit(0)\n"
    )
    script.write_text(src, encoding="utf-8")
    script.chmod(script.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return script


def test_ac_build_011_invalid_json_tree_source_returns_3(tmp_path, monkeypatch, capsys):
    workspace = tmp_path / "ws"
    sources = workspace / "sources"
    sources.mkdir(parents=True)

    duckdb_path = (tmp_path / "out.duckdb").as_posix()
    toml = (
        "[model]\n"
        "provider = \"none\"\n"
        "\n"
        "[output]\n"
        "duckdb_path = " + repr(duckdb_path) + "\n"
    )
    (workspace / "factpull.toml").write_text(toml, encoding="utf-8")

    (sources / "t.csv").write_bytes(b"id\n1\n")
    (sources / "bad.json").write_bytes(b"{\"a\": }")

    log_path = tmp_path / "dmt.log"
    log_path.write_text("", encoding="utf-8")
    fake_dmt = _write_fake_dmt(tmp_path, log_path)
    monkeypatch.setenv("FACTPULL_DMT", str(fake_dmt))

    code = build_task.main(["build", "--workspace", str(workspace)])
    captured = capsys.readouterr()

    assert code == 3
    assert captured.err.startswith("factpull: "), captured.err
    assert "invalid JSON" in captured.err, captured.err

    log_text = log_path.read_text(encoding="utf-8") if os.path.exists(log_path) else ""
    assert log_text == ""