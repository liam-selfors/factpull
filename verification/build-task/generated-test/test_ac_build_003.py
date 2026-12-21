# hotdocs-criterion: sha256:ba194d5250ae7e36472c4a41e446a1326e134a871470d068a997dba9ca98f329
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
    toml = "[output]\n" + "duckdb_path = " + json.dumps(duckdb_path) + "\n"
    (ws / "factpull.toml").write_text(toml, encoding="utf-8")
    for name, text in files.items():
        (sources / name).write_text(text, encoding="utf-8")
    return str(ws)


def make_fake_dmt(tmp_path, fail_compile=False):
    log_path = str(tmp_path / "dmt.log")
    script_path = tmp_path / "fake_dmt"
    src = "#!" + sys.executable + "\n"
    src += "import sys\n"
    src += "arg = sys.argv[1] if len(sys.argv) > 1 else ''\n"
    src += "with open(" + repr(log_path) + ", 'a', encoding='utf-8') as f:\n"
    src += "    f.write(arg + '\\n')\n"
    if fail_compile:
        src += "if arg == " + repr("compile") + ":\n"
        src += "    print(" + repr("models/factpull.yml:3: error E104: bad thing") + ")\n"
        src += "    sys.exit(1)\n"
    src += "if arg == " + repr("test") + ":\n"
    src += "    print(" + repr("Tests: 1 passed, 0 failed, 0errored".replace("0errored", "0 errored")) + ")\n"
    src += "sys.exit(0)\n"
    script_path.write_text(src, encoding="utf-8")
    os.chmod(str(script_path), os.stat(str(script_path)).st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return str(script_path), log_path


def repo_root_for(tmp_path):
    root = tmp_path / "repo_root"
    root.mkdir(exist_ok=True)
    return str(root)


def test_dmt_compile_failure_reports_and_stops(tmp_path, monkeypatch, capsys):
    w = make_workspace(tmp_path, {"t.csv": "id\n1\n"})
    dmt_path, log_path = make_fake_dmt(tmp_path, fail_compile=True)
    monkeypatch.setenv("FACTPULL_DMT", dmt_path)

    code = build_task.main(["build", "--workspace", w], repo_root=repo_root_for(tmp_path))
    out, err = capsys.readouterr()

    assert code == 1
    assert "factpull: dmt compile failed (exit 1)" in err
    assert "  models/factpull.yml:3: error E104: bad thing" in err

    with open(log_path, encoding="utf-8") as f:
        logged = [line for line in f.read().splitlines() if line.strip()]
    assert logged == ["compile"]

    lines = out.splitlines()
    assert len(lines) >= 2
    assert lines[0] == "Read 1 table(s) from 1 source(s); skipped 0 source(s) of other kinds"
    assert lines[1].startswith("Model: 1 entities, 0 relationships -> ")


def test_no_table_or_conversation_sources(tmp_path, monkeypatch, capsys):
    w = make_workspace(tmp_path, {"memo.md": "# Memo\n\nSome notes.\n"})
    dmt_path, _log_path = make_fake_dmt(tmp_path)
    monkeypatch.setenv("FACTPULL_DMT", dmt_path)

    code = build_task.main(["build", "--workspace", w], repo_root=repo_root_for(tmp_path))
    _out, err = capsys.readouterr()

    assert code == 1
    assert "factpull: no table or conversation sources found" in err


def test_dmt_not_found_returns_3(tmp_path, monkeypatch, capsys):
    w = make_workspace(tmp_path, {"t.csv": "id\n1\n"})
    monkeypatch.setenv("FACTPULL_DMT", "/no/such/dmt")

    code = build_task.main(["build", "--workspace", w], repo_root=repo_root_for(tmp_path))
    _out, err = capsys.readouterr()

    assert code == 3
    assert err.startswith("factpull: ")