# hotdocs-criterion: sha256:07d43f9ef435a68fd2f2751a18d633917eb7fe042296835a3b18c813011768b4
import os
import stat
import sys
from pathlib import Path

import build_task


def _repo_root():
    gen = next(p for p in Path(build_task.__file__).resolve().parents if p.name == "gen")
    return str(gen.parent)


def _make_workspace(tmp_path, files):
    w = tmp_path / "ws"
    sources = w / "sources"
    sources.mkdir(parents=True)
    toml = "[output]\n" + "duckdb_path = " + repr(str(tmp_path / "out.duckdb")) + "\n"
    (w / "factpull.toml").write_text(toml, encoding="utf-8")
    for name, text in files.items():
        (sources / name).write_text(text, encoding="utf-8")
    return w


def _make_fake_dmt(tmp_path, fail_compile):
    log = tmp_path / "dmt.log"
    script = tmp_path / "fake_dmt"
    src = "#!" + sys.executable + "\n"
    src += "import sys\n"
    src += "log = " + repr(str(log)) + "\n"
    src += "arg = sys.argv[1] if len(sys.argv) > 1 else ''\n"
    src += "with open(log, 'a') as f:\n"
    src += "    f.write(arg + '\\n')\n"
    if fail_compile:
        src += "if arg == 'compile':\n"
        src += "    print(" + repr("models/factpull.yml:3: error E104: bad thing") + ")\n"
        src += "    sys.exit(1)\n"
    src += "if arg == 'test':\n"
    src += "    print(" + repr("Tests: 1 passed, 0 failed, 0 errored") + ")\n"
    src += "sys.exit(0)\n"
    script.write_text(src, encoding="utf-8")
    script.chmod(script.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return script, log


def test_compile_failure_stops_and_reports(tmp_path, monkeypatch, capsys):
    w = _make_workspace(tmp_path, {"t.csv": "id\n1\n"})
    dmt, log = _make_fake_dmt(tmp_path, fail_compile=True)
    monkeypatch.setenv("FACTPULL_DMT", str(dmt))

    rc = build_task.main(["build", "--workspace", str(w)], repo_root=_repo_root())
    out, err = capsys.readouterr()

    assert rc == 1
    assert "factpull: dmt compile failed (exit 1)" in err
    assert "  models/factpull.yml:3: error E104: bad thing" in err
    assert log.read_text(encoding="utf-8").splitlines() == ["compile"]
    lines = out.splitlines()
    assert len(lines) >= 2
    assert lines[0] == "Read 1 table(s) from 1 source(s); skipped 0 source(s) of other kinds"
    assert lines[1].startswith("Model: 1 entities, 0 relationships -> ")


def test_no_table_sources(tmp_path, monkeypatch, capsys):
    w = _make_workspace(tmp_path, {"memo.md": "# Memo\n\nHello.\n"})
    dmt, log = _make_fake_dmt(tmp_path, fail_compile=False)
    monkeypatch.setenv("FACTPULL_DMT", str(dmt))

    rc = build_task.main(["build", "--workspace", str(w)], repo_root=_repo_root())
    out, err = capsys.readouterr()

    assert rc == 1
    assert "factpull: no table sources found" in err


def test_dmt_not_found(tmp_path, monkeypatch, capsys):
    w = _make_workspace(tmp_path, {"t.csv": "id\n1\n"})
    monkeypatch.setenv("FACTPULL_DMT", "/no/such/dmt")

    rc = build_task.main(["build", "--workspace", str(w)], repo_root=_repo_root())
    out, err = capsys.readouterr()

    assert rc == 3
    assert err.startswith("factpull: ")