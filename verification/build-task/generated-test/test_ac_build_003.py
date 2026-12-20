# hotdocs-criterion: sha256:f0f94cfefdf68e8cfd3f23635ed04d21d8a4ac58e54d6207a1393eae047deb4b
import json
import os
import stat
import sys

import build_task


def make_fake_dmt(tmp_path):
    log_path = tmp_path / "dmt.log"
    script_path = tmp_path / "fake_dmt"
    source = (
        "#!" + sys.executable + "\n"
        "import sys\n"
        "arg = sys.argv[1] if len(sys.argv) > 1 else ''\n"
        "with open(" + repr(str(log_path)) + ", 'a', encoding='utf-8') as f:\n"
        "    f.write(arg + '\\n')\n"
        "if arg == 'compile':\n"
        "    print(" + repr("models/factpull.yml:3: error E104: bad thing") + ")\n"
        "    sys.exit(1)\n"
        "if arg == 'test':\n"
        "    print(" + repr("Tests: 1 passed, 0 failed, 0 errored") + ")\n"
        "sys.exit(0)\n"
    )
    script_path.write_text(source, encoding="utf-8")
    mode = os.stat(script_path).st_mode
    os.chmod(script_path, mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return script_path, log_path


def make_workspace(tmp_path):
    ws = tmp_path / "ws"
    ws.mkdir()
    toml = (
        "[model]\n"
        "provider = \"none\"\n"
        "\n"
        "[output]\n"
        "duckdb_path = " + json.dumps(str(tmp_path / "out.duckdb")) + "\n"
    )
    (ws / "factpull.toml").write_text(toml, encoding="utf-8")
    (ws / "sources").mkdir()
    return ws


def read_log(log_path):
    if not log_path.exists():
        return []
    return [line for line in log_path.read_text(encoding="utf-8").splitlines() if line != ""]


def test_compile_failure_stops_build(tmp_path, monkeypatch, capsys):
    dmt, log_path = make_fake_dmt(tmp_path)
    monkeypatch.setenv("FACTPULL_DMT", str(dmt))
    ws = make_workspace(tmp_path)
    (ws / "sources" / "t.csv").write_text("id\n1\n", encoding="utf-8")

    rc = build_task.main(["build", "--workspace", str(ws)])
    captured = capsys.readouterr()

    assert rc == 1, captured
    assert "factpull: dmt compile failed (exit 1)" in captured.err
    assert "  models/factpull.yml:3: error E104: bad thing" in captured.err
    assert read_log(log_path) == ["compile"]
    lines = captured.out.splitlines()
    assert len(lines) >= 2, captured.out
    assert lines[0] == "Read 1 table(s) from 1 source(s); skipped 0 source(s) of other kinds"
    assert lines[1].startswith("Model: 1 entities, 0 relationships -> ")


def test_no_table_or_conversation_sources(tmp_path, monkeypatch, capsys):
    dmt, log_path = make_fake_dmt(tmp_path)
    monkeypatch.setenv("FACTPULL_DMT", str(dmt))
    ws = make_workspace(tmp_path)
    (ws / "sources" / "memo.md").write_text("# Memo\n\nSome notes.\n", encoding="utf-8")

    rc = build_task.main(["build", "--workspace", str(ws)])
    captured = capsys.readouterr()

    assert rc == 1, captured
    assert "factpull: no table or conversation sources found" in captured.err


def test_dmt_not_found_returns_3(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("FACTPULL_DMT", "/no/such/dmt")
    ws = make_workspace(tmp_path)
    (ws / "sources" / "t.csv").write_text("id\n1\n", encoding="utf-8")

    rc = build_task.main(["build", "--workspace", str(ws)])
    captured = capsys.readouterr()

    assert rc == 3, captured
    assert captured.err.startswith("factpull: "), captured.err