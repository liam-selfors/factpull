# hotdocs-criterion: sha256:faa51884b60e4e1840efda031cfedcb9e0886d9eca3f89b266e6981824d88713
import os
import stat
import sys

import build_task


def _write_workspace(tmp_path, files):
    w = tmp_path / "ws"
    (w / "sources").mkdir(parents=True)
    duckdb_path = str(tmp_path / "out.duckdb")
    (w / "factpull.toml").write_text(
        "[output]\n" + "duckdb_path = " + repr(duckdb_path) + "\n",
        encoding="utf-8",
    )
    for name, text in files.items():
        (w / "sources" / name).write_text(text, encoding="utf-8")
    return str(w)


def _write_fake_dmt(tmp_path, compile_fails):
    log_path = tmp_path / "dmt.log"
    script = tmp_path / "fake_dmt"
    src = (
        "#!" + sys.executable + "\n"
        "import sys\n"
        "arg = sys.argv[1] if len(sys.argv) > 1 else ''\n"
        "with open(" + repr(str(log_path)) + ", 'a', encoding='utf-8') as f:\n"
        "    f.write(arg + '\\n')\n"
    )
    if compile_fails:
        src += (
            "if arg == 'compile':\n"
            "    print(" + repr("models/factpull.yml:3: error E104: bad thing") + ")\n"
            "    sys.stdout.flush()\n"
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


def test_dmt_compile_failure_reports_diagnostics_and_stops(tmp_path, monkeypatch, capsys):
    w = _write_workspace(tmp_path, {"t.csv": "id\n1\n"})
    dmt, log_path = _write_fake_dmt(tmp_path, compile_fails=True)
    monkeypatch.setenv("FACTPULL_DMT", dmt)

    rc = build_task.main(["build", "--workspace", w])
    out, err = capsys.readouterr()

    assert rc == 1
    assert "factpull: dmt compile failed (exit 1)" in err
    assert "  models/factpull.yml:3: error E104: bad thing" in err

    logged = log_path.read_text(encoding="utf-8").splitlines() if log_path.exists() else []
    assert logged == ["compile"]

    lines = out.split("\n")
    assert len(lines) >= 2
    assert lines[0] == "Read 1 table(s) from 1 source(s); skipped 0 source(s) of other kinds"
    assert lines[1].startswith("Model: 1 entities, 0 relationships -> ")


def test_no_table_or_conversation_sources(tmp_path, monkeypatch, capsys):
    w = _write_workspace(tmp_path, {"memo.md": "# Memo\n\nSome notes.\n"})
    dmt, _ = _write_fake_dmt(tmp_path, compile_fails=False)
    monkeypatch.setenv("FACTPULL_DMT", dmt)

    rc = build_task.main(["build", "--workspace", w])
    out, err = capsys.readouterr()

    assert rc == 1
    assert "factpull: no table or conversation sources found" in err


def test_dmt_not_found_returns_3(tmp_path, monkeypatch, capsys):
    w = _write_workspace(tmp_path, {"t.csv": "id\n1\n"})
    monkeypatch.setenv("FACTPULL_DMT", "/no/such/dmt")

    rc = build_task.main(["build", "--workspace", w])
    out, err = capsys.readouterr()

    assert rc == 3
    assert err.startswith("factpull: ")