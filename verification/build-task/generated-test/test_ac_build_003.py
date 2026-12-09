# hotdocs-criterion: sha256:74e0763e261a95a412dbba8155e2da79267972db3a330fecfdcf14c42c5b65c0
import os
import stat
import sys

import build_task


def make_workspace(tmp_path, files):
    w = tmp_path / "w"
    (w / "sources").mkdir(parents=True)
    db_path = str(tmp_path / "out.duckdb")
    toml = (
        "[model]\n"
        + "provider = " + repr("none") + "\n"
        + "\n[output]\n"
        + "duckdb_path = " + repr(db_path) + "\n"
    )
    (w / "factpull.toml").write_text(toml, encoding="utf-8")
    for name, text in files.items():
        (w / "sources" / name).write_text(text, encoding="utf-8")
    return str(w)


def make_fake_dmt(tmp_path):
    log_path = str(tmp_path / "dmt.log")
    script_path = tmp_path / "fake_dmt"
    src = (
        "#!" + sys.executable + "\n"
        + "import sys\n"
        + "arg = sys.argv[1] if len(sys.argv) > 1 else ''\n"
        + "with open(" + repr(log_path) + ", 'a', encoding='utf-8') as f:\n"
        + "    f.write(arg + '\\n')\n"
        + "if arg == " + repr("compile") + ":\n"
        + "    print(" + repr("models/factpull.yml:3: error E104: bad thing") + ")\n"
        + "    sys.exit(1)\n"
        + "if arg == " + repr("test") + ":\n"
        + "    print(" + repr("Tests: 1 passed, 0 failed, 0 errored") + ")\n"
        + "sys.exit(0)\n"
    )
    script_path.write_text(src, encoding="utf-8")
    script_path.chmod(script_path.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return str(script_path), log_path


def test_compile_failure_stops_build(tmp_path, monkeypatch, capsys):
    w = make_workspace(tmp_path, {"t.csv": "id\n1\n"})
    dmt, log_path = make_fake_dmt(tmp_path)
    monkeypatch.setenv(build_task.DMT_ENV, dmt)
    monkeypatch.setenv("FACTPULL_DMT", dmt)

    rc = build_task.main(["build", "--workspace", w], repo_root=str(tmp_path))
    out, err = capsys.readouterr()

    assert rc == 1
    assert "factpull: dmt compile failed (exit 1)" in err
    assert "  models/factpull.yml:3: error E104: bad thing" in err

    with open(log_path, encoding="utf-8") as f:
        logged = [line for line in f.read().splitlines() if line]
    assert logged == ["compile"]

    lines = out.splitlines()
    assert len(lines) >= 2
    assert lines[0] == "Read 1 table(s) from 1 source(s); skipped 0 source(s) of other kinds"
    assert lines[1].startswith("Model: 1 entities, 0 relationships -> ")


def test_no_table_or_conversation_sources(tmp_path, monkeypatch, capsys):
    w = make_workspace(tmp_path, {"memo.md": "# Memo\n\nSome notes.\n"})
    dmt, _log_path = make_fake_dmt(tmp_path)
    monkeypatch.setenv("FACTPULL_DMT", dmt)

    rc = build_task.main(["build", "--workspace", w], repo_root=str(tmp_path))
    _out, err = capsys.readouterr()

    assert rc == 1
    assert "factpull: no table or conversation sources found" in err


def test_dmt_not_found_returns_3(tmp_path, monkeypatch, capsys):
    w = make_workspace(tmp_path, {"t.csv": "id\n1\n"})
    monkeypatch.setenv("FACTPULL_DMT", "/no/such/dmt")

    rc = build_task.main(["build", "--workspace", w], repo_root=str(tmp_path))
    _out, err = capsys.readouterr()

    assert rc == 3
    assert err.startswith("factpull: ")