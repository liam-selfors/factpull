# hotdocs-criterion: sha256:5e4db6d332ef7784e6eec939aaae1392807dad14080f5e08f1c22e6201abc74c
import os
import stat
import sys

import build_task


def make_workspace(tmp_path, files):
    w = tmp_path / "ws"
    (w / "sources").mkdir(parents=True)
    duckdb_path = str(tmp_path / "out.duckdb")
    toml = (
        "[model]\n"
        "provider = \"none\"\n"
        "\n"
        "[output]\n"
        "duckdb_path = " + repr(duckdb_path) + "\n"
    )
    (w / "factpull.toml").write_text(toml, encoding="utf-8")
    for name, text in files.items():
        (w / "sources" / name).write_text(text, encoding="utf-8")
    return str(w)


def make_fake_dmt(tmp_path, log_path, fail_compile):
    script = tmp_path / "fake_dmt"
    src = (
        "#!" + sys.executable + "\n"
        "import sys\n"
        "log = " + repr(str(log_path)) + "\n"
        "arg = sys.argv[1] if len(sys.argv) > 1 else ''\n"
        "with open(log, 'a', encoding='utf-8') as f:\n"
        "    f.write(arg + '\\n')\n"
        "if arg == 'compile' and " + repr(bool(fail_compile)) + ":\n"
        "    print(" + repr("models/factpull.yml:3: error E104: bad thing") + ")\n"
        "    sys.stdout.flush()\n"
        "    sys.exit(1)\n"
        "if arg == 'test':\n"
        "    print(" + repr("Tests: 1 passed, 0 failed, 0 errored") + ")\n"
        "sys.exit(0)\n"
    )
    script.write_text(src, encoding="utf-8")
    mode = os.stat(script).st_mode
    os.chmod(script, mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return str(script)


def test_dmt_compile_failure_stops_build(tmp_path, monkeypatch, capsys):
    w = make_workspace(tmp_path, {"t.csv": "id\n1\n"})
    log_path = tmp_path / "dmt.log"
    dmt = make_fake_dmt(tmp_path, log_path, fail_compile=True)
    monkeypatch.setenv("FACTPULL_DMT", dmt)

    rc = build_task.main(["build", "--workspace", w])
    out, err = capsys.readouterr()

    assert rc == 1
    assert "factpull: dmt compile failed (exit 1)" in err
    assert "  models/factpull.yml:3: error E104: bad thing" in err

    log_lines = log_path.read_text(encoding="utf-8").splitlines()
    assert log_lines == ["compile"]

    lines = out.splitlines()
    assert len(lines) >= 2, out
    assert lines[0] == "Read 1 table(s) from 1 source(s); skipped 0 source(s) of other kinds"
    assert lines[1].startswith("Model: 1 entities, 0 relationships -> ")


def test_no_table_or_conversation_sources(tmp_path, monkeypatch, capsys):
    w = make_workspace(tmp_path, {"memo.md": "# Memo\n\nSome notes.\n"})
    log_path = tmp_path / "dmt.log"
    dmt = make_fake_dmt(tmp_path, log_path, fail_compile=False)
    monkeypatch.setenv("FACTPULL_DMT", dmt)

    rc = build_task.main(["build", "--workspace", w])
    out, err = capsys.readouterr()

    assert rc == 1
    assert "factpull: no table or conversation sources found" in err


def test_dmt_not_found_returns_3(tmp_path, monkeypatch, capsys):
    w = make_workspace(tmp_path, {"t.csv": "id\n1\n"})
    monkeypatch.setenv("FACTPULL_DMT", "/no/such/dmt")

    rc = build_task.main(["build", "--workspace", w])
    out, err = capsys.readouterr()

    assert rc == 3
    assert err.startswith("factpull: "), err