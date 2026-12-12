# hotdocs-criterion: sha256:27ee8b3b62d083db11caff0a8a52ee4eae8206767e290e183ae79c9b1bc7aac0
import os
import stat
import sys

import build_task


def make_workspace(tmp_path, files):
    ws = tmp_path / "ws"
    (ws / "sources").mkdir(parents=True)
    duckdb_path = str(tmp_path / "out.duckdb")
    toml = (
        "[model]\n"
        "provider = \"none\"\n"
        "\n"
        "[output]\n"
        "duckdb_path = " + repr(duckdb_path).replace("'", "\"") + "\n"
    )
    # Use a TOML literal string to avoid escaping issues
    toml = (
        "[model]\n"
        "provider = \"none\"\n"
        "\n"
        "[output]\n"
        "duckdb_path = '" + duckdb_path + "'\n"
    )
    (ws / "factpull.toml").write_text(toml, encoding="utf-8")
    for name, text in files.items():
        (ws / "sources" / name).write_text(text, encoding="utf-8")
    return ws


def make_fake_dmt(tmp_path, compile_fails):
    log_path = str(tmp_path / "dmt.log")
    script = tmp_path / "fake_dmt"
    src = (
        "#!" + sys.executable + "\n"
        "import sys\n"
        "arg = sys.argv[1] if len(sys.argv) > 1 else ''\n"
        "with open(" + repr(log_path) + ", 'a', encoding='utf-8') as f:\n"
        "    f.write(arg + '\\n')\n"
    )
    if compile_fails:
        src += (
            "if arg == 'compile':\n"
            "    print(" + repr("models/factpull.yml:3: error E104: bad thing") + ")\n"
            "    sys.exit(1)\n"
        )
    src += (
        "if arg == 'test':\n"
        "    print(" + repr("Tests: 1 passed, 0 failed, 0 errored") + ")\n"
        "sys.exit(0)\n"
    )
    script.write_text(src, encoding="utf-8")
    script.chmod(script.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return str(script), log_path


def test_compile_failure_stops_and_reports(tmp_path, monkeypatch, capsys):
    ws = make_workspace(tmp_path, {"t.csv": "id\n1\n"})
    dmt, log_path = make_fake_dmt(tmp_path, compile_fails=True)
    monkeypatch.setenv("FACTPULL_DMT", dmt)

    rc = build_task.main(["build", "--workspace", str(ws)])
    out, err = capsys.readouterr()

    assert rc == 1
    assert "factpull: dmt compile failed (exit 1)" in err
    assert "  models/factpull.yml:3: error E104: bad thing" in err

    with open(log_path, encoding="utf-8") as f:
        logged = [line for line in f.read().splitlines() if line != ""]
    assert logged == ["compile"]

    lines = out.splitlines()
    assert len(lines) >= 2
    assert lines[0] == "Read 1 table(s) from 1 source(s); skipped 0 source(s) of other kinds"
    assert lines[1].startswith("Model: 1 entities, 0 relationships -> ")


def test_no_table_or_conversation_sources(tmp_path, monkeypatch, capsys):
    ws = make_workspace(tmp_path, {"memo.md": "# Memo\n\nSome text.\n"})
    dmt, _ = make_fake_dmt(tmp_path, compile_fails=False)
    monkeypatch.setenv("FACTPULL_DMT", dmt)

    rc = build_task.main(["build", "--workspace", str(ws)])
    out, err = capsys.readouterr()

    assert rc == 1
    assert "factpull: no table or conversation sources found" in err


def test_dmt_not_found_returns_3(tmp_path, monkeypatch, capsys):
    ws = make_workspace(tmp_path, {"t.csv": "id\n1\n"})
    monkeypatch.setenv("FACTPULL_DMT", "/no/such/dmt")

    rc = build_task.main(["build", "--workspace", str(ws)])
    out, err = capsys.readouterr()

    assert rc == 3
    assert err.startswith("factpull: ")