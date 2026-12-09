# hotdocs-criterion: sha256:5851386d520c681961772702b9ff2088b3530dca52731e066432b50546031ff9
import os
import stat
import sys

import build_task


def make_workspace(tmp_path, files):
    w = tmp_path / "ws"
    w.mkdir()
    toml = (
        "[model]\n"
        + "provider = 'none'\n"
        + "\n"
        + "[output]\n"
        + "duckdb_path = " + repr(str(tmp_path / "out.duckdb")) + "\n"
    )
    (w / "factpull.toml").write_text(toml, encoding="utf-8")
    src = w / "sources"
    src.mkdir()
    for name, text in files.items():
        (src / name).write_text(text, encoding="utf-8")
    return str(w)


def make_fake_dmt(tmp_path, compile_fails):
    log = tmp_path / "dmt.log"
    script = tmp_path / "fake_dmt"
    body = (
        "#!" + sys.executable + "\n"
        + "import sys\n"
        + "arg = sys.argv[1] if len(sys.argv) > 1 else ''\n"
        + "with open(" + repr(str(log)) + ", 'a') as f:\n"
        + "    f.write(arg + '\\n')\n"
    )
    if compile_fails:
        body += (
            "if arg == 'compile':\n"
            + "    print(" + repr("models/factpull.yml:3: error E104: bad thing") + ")\n"
            + "    sys.stdout.flush()\n"
            + "    sys.exit(1)\n"
        )
    body += (
        "if arg == 'test':\n"
        + "    print(" + repr("Tests: 1 passed, 0 failed, 0 errored") + ")\n"
        + "sys.exit(0)\n"
    )
    script.write_text(body, encoding="utf-8")
    script.chmod(script.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return str(script), log


def test_dmt_compile_failure_stops_and_reports(tmp_path, monkeypatch, capsys):
    w = make_workspace(tmp_path, {"t.csv": "id\n1\n"})
    dmt, log = make_fake_dmt(tmp_path, compile_fails=True)
    monkeypatch.setenv("FACTPULL_DMT", dmt)

    code = build_task.main(["build", "--workspace", w])
    out, err = capsys.readouterr()

    assert code == 1
    assert "factpull: dmt compile failed (exit 1)" in err
    assert "  models/factpull.yml:3: error E104: bad thing" in err
    assert log.read_text(encoding="utf-8").splitlines() == ["compile"]
    lines = out.splitlines()
    assert len(lines) >= 2
    assert lines[0] == "Read 1 table(s) from 1 source(s); skipped 0 source(s) of other kinds"
    assert lines[1].startswith("Model: 1 entities, 0 relationships -> ")


def test_no_table_or_conversation_sources(tmp_path, monkeypatch, capsys):
    w = make_workspace(tmp_path, {"memo.md": "# Memo\n\nSome text.\n"})
    dmt, _log = make_fake_dmt(tmp_path, compile_fails=False)
    monkeypatch.setenv("FACTPULL_DMT", dmt)

    code = build_task.main(["build", "--workspace", w])
    _out, err = capsys.readouterr()

    assert code == 1
    assert "factpull: no table or conversation sources found" in err


def test_dmt_not_found_returns_3(tmp_path, monkeypatch, capsys):
    w = make_workspace(tmp_path, {"t.csv": "id\n1\n"})
    monkeypatch.setenv("FACTPULL_DMT", "/no/such/dmt")

    code = build_task.main(["build", "--workspace", w])
    _out, err = capsys.readouterr()

    assert code == 3
    assert err.startswith("factpull: ")