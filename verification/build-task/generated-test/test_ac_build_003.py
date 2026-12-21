# hotdocs-criterion: sha256:0e62954baf13e556f8fddb41777ad47a03e45d1887c07f6b4333c865a8bff619
import json
import os
import stat
import sys

import build_task


def make_workspace(tmp_path, files):
    ws = tmp_path / "ws"
    sources = ws / "sources"
    sources.mkdir(parents=True)
    duckdb_path = str(tmp_path / "out.duckdb")
    toml = (
        "[model]\n"
        + "provider = \"none\"\n"
        + "\n"
        + "[output]\n"
        + "duckdb_path = " + json.dumps(duckdb_path) + "\n"
    )
    (ws / "factpull.toml").write_text(toml, encoding="utf-8")
    for name, text in files.items():
        (sources / name).write_text(text, encoding="utf-8")
    return ws


def make_fake_dmt(tmp_path, log_path, fail_compile):
    script = tmp_path / "dmt"
    src = (
        "#!" + sys.executable + "\n"
        + "import sys\n"
        + "arg = sys.argv[1] if len(sys.argv) > 1 else ''\n"
        + "with open(" + repr(str(log_path)) + ", 'a', encoding='utf-8') as f:\n"
        + "    f.write(arg + '\\n')\n"
    )
    if fail_compile:
        src += (
            "if arg == 'compile':\n"
            + "    print(" + repr("models/factpull.yml:3: error E104: bad thing") + ")\n"
            + "    sys.exit(1)\n"
        )
    src += (
        "if arg == 'test':\n"
        + "    print(" + repr("Tests: 1 passed, 0 failed, 0 errored") + ")\n"
        + "sys.exit(0)\n"
    )
    script.write_text(src, encoding="utf-8")
    script.chmod(script.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return script


def test_dmt_compile_failure_reports_and_stops(tmp_path, monkeypatch, capsys):
    ws = make_workspace(tmp_path, {"t.csv": "id\n1\n"})
    log_path = tmp_path / "dmt.log"
    dmt = make_fake_dmt(tmp_path, log_path, fail_compile=True)
    monkeypatch.setenv(build_task.DMT_ENV, str(dmt))
    monkeypatch.setenv("FACTPULL_DMT", str(dmt))

    code = build_task.main(["build", "--workspace", str(ws)])
    out, err = capsys.readouterr()

    assert code == 1
    assert "factpull: dmt compile failed (exit 1)" in err
    assert "  models/factpull.yml:3: error E104: bad thing" in err
    assert log_path.read_text(encoding="utf-8").splitlines() == ["compile"]
    lines = out.splitlines()
    assert len(lines) >= 2
    assert lines[0] == "Read 1 table(s) from 1 source(s); skipped 0 source(s) of other kinds"
    assert lines[1].startswith("Model: 1 entities, 0 relationships -> ")


def test_no_table_or_conversation_sources(tmp_path, monkeypatch, capsys):
    ws = make_workspace(tmp_path, {"memo.md": "# Memo\n\nSome notes.\n"})
    log_path = tmp_path / "dmt.log"
    dmt = make_fake_dmt(tmp_path, log_path, fail_compile=False)
    monkeypatch.setenv("FACTPULL_DMT", str(dmt))

    code = build_task.main(["build", "--workspace", str(ws)])
    out, err = capsys.readouterr()

    assert code == 1
    assert "factpull: no table or conversation sources found" in err


def test_dmt_not_found_returns_3(tmp_path, monkeypatch, capsys):
    ws = make_workspace(tmp_path, {"t.csv": "id\n1\n"})
    monkeypatch.setenv("FACTPULL_DMT", "/no/such/dmt")

    code = build_task.main(["build", "--workspace", str(ws)])
    out, err = capsys.readouterr()

    assert code == 3
    assert err.startswith("factpull: ")