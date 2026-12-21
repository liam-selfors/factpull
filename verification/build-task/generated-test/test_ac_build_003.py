# hotdocs-criterion: sha256:bd6168a10ce99155fbbedb1d0e885d4a98dce1287696888495b339a076303fea
import os
import stat
import sys

import build_task


DIAG = "models/factpull.yml:3: error E104: bad thing"


def make_workspace(tmp_path, files):
    ws = tmp_path / "ws"
    sources = ws / "sources"
    sources.mkdir(parents=True)
    duckdb_path = str(tmp_path / "out.duckdb")
    toml = (
        "[sources]\n"
        "paths = [\"sources\"]\n"
        "\n"
        "[model]\n"
        "provider = \"none\"\n"
        "\n"
        "[output]\n"
        "duckdb_path = " + _toml_str(duckdb_path) + "\n"
    )
    (ws / "factpull.toml").write_text(toml, encoding="utf-8")
    for name, text in files.items():
        (sources / name).write_text(text, encoding="utf-8")
    return ws


def _toml_str(value):
    return "\"" + value.replace("\\", "\\\\").replace("\"", "\\\"") + "\""


def make_fake_dmt(tmp_path, compile_fails):
    log_path = tmp_path / "dmt.log"
    script = tmp_path / "fake_dmt"
    src = (
        "#!" + sys.executable + "\n"
        "import sys\n"
        "arg = sys.argv[1] if len(sys.argv) > 1 else ''\n"
        "with open(" + repr(str(log_path)) + ", 'a', encoding='utf-8') as f:\n"
        "    f.write(arg + '\\n')\n"
        "if arg == 'compile' and " + repr(bool(compile_fails)) + ":\n"
        "    print(" + repr(DIAG) + ")\n"
        "    sys.exit(1)\n"
        "if arg == 'test':\n"
        "    print(" + repr("Tests: 1 passed, 0 failed, 0 errored") + ")\n"
        "sys.exit(0)\n"
    )
    script.write_text(src, encoding="utf-8")
    script.chmod(script.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return script, log_path


def test_compile_failure_reports_and_stops(tmp_path, monkeypatch, capsys):
    ws = make_workspace(tmp_path, {"t.csv": "id\n1\n"})
    script, log_path = make_fake_dmt(tmp_path, compile_fails=True)
    monkeypatch.setenv("FACTPULL_DMT", str(script))

    rc = build_task.main(["build", "--workspace", str(ws)])
    out, err = capsys.readouterr()

    assert rc == 1
    assert "factpull: dmt compile failed (exit 1)" in err
    assert "  " + DIAG in err
    assert log_path.read_text(encoding="utf-8").splitlines() == ["compile"]
    lines = out.splitlines()
    assert len(lines) >= 2, out
    assert lines[0] == "Read 1 table(s) from 1 source(s); skipped 0 source(s) of other kinds"
    assert lines[1].startswith("Model: 1 entities, 0 relationships -> ")


def test_no_table_or_conversation_sources(tmp_path, monkeypatch, capsys):
    ws = make_workspace(tmp_path, {"memo.md": "# Memo\n\nSome notes.\n"})
    script, _log_path = make_fake_dmt(tmp_path, compile_fails=False)
    monkeypatch.setenv("FACTPULL_DMT", str(script))

    rc = build_task.main(["build", "--workspace", str(ws)])
    _out, err = capsys.readouterr()

    assert rc == 1
    assert "factpull: no table or conversation sources found" in err


def test_dmt_not_found_returns_3(tmp_path, monkeypatch, capsys):
    ws = make_workspace(tmp_path, {"t.csv": "id\n1\n"})
    monkeypatch.setenv("FACTPULL_DMT", "/no/such/dmt")
    assert not os.path.exists("/no/such/dmt")

    rc = build_task.main(["build", "--workspace", str(ws)])
    _out, err = capsys.readouterr()

    assert rc == 3
    assert err.startswith("factpull: ")