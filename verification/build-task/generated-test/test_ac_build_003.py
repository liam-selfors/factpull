# hotdocs-criterion: sha256:48da269677e21c37a0a01b827ff627a24c1161da341e543f4bb4a71db9552213
import os
import stat
import sys
from pathlib import Path

import build_task


def repo_root():
    for p in Path(build_task.__file__).resolve().parents:
        if p.name == "gen":
            return str(p.parent)
    return os.getcwd()


def make_workspace(tmp_path, sources):
    w = tmp_path / "ws"
    (w / "sources").mkdir(parents=True)
    duckdb_path = str(tmp_path / "out.duckdb")
    toml = (
        "[model]\n"
        + "provider = " + repr("none").replace("'", '"') + "\n"
        + "\n"
        + "[output]\n"
        + "duckdb_path = " + repr(duckdb_path).replace("'", '"') + "\n"
    )
    (w / "factpull.toml").write_text(toml, encoding="utf-8")
    for name, text in sources.items():
        (w / "sources" / name).write_text(text, encoding="utf-8")
    return w


def make_fake_dmt(tmp_path, log_path, fail_compile):
    script = tmp_path / "fake_dmt"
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


def test_compile_failure_stops_build(tmp_path, monkeypatch, capsys):
    w = make_workspace(tmp_path, {"t.csv": "id\n1\n"})
    log_path = tmp_path / "dmt.log"
    dmt = make_fake_dmt(tmp_path, log_path, fail_compile=True)
    monkeypatch.setenv("FACTPULL_DMT", str(dmt))

    rc = build_task.main(["build", "--workspace", str(w)], repo_root=repo_root())
    out, err = capsys.readouterr()

    assert rc == 1
    assert "factpull: dmt compile failed (exit 1)" in err
    assert "  models/factpull.yml:3: error E104: bad thing" in err
    assert log_path.read_text(encoding="utf-8").splitlines() == ["compile"]
    lines = out.splitlines()
    assert len(lines) >= 2
    assert lines[0] == "Read 1 table(s) from 1 source(s); skipped 0 source(s) of other kinds"
    assert lines[1].startswith("Model: 1 entities, 0 relationships -> ")


def test_no_table_or_conversation_sources(tmp_path, monkeypatch, capsys):
    w = make_workspace(tmp_path, {"memo.md": "# Memo\n\nSome text.\n"})
    log_path = tmp_path / "dmt.log"
    dmt = make_fake_dmt(tmp_path, log_path, fail_compile=False)
    monkeypatch.setenv("FACTPULL_DMT", str(dmt))

    rc = build_task.main(["build", "--workspace", str(w)], repo_root=repo_root())
    out, err = capsys.readouterr()

    assert rc == 1
    assert "factpull: no table or conversation sources found" in err


def test_dmt_not_found_returns_3(tmp_path, monkeypatch, capsys):
    w = make_workspace(tmp_path, {"t.csv": "id\n1\n"})
    monkeypatch.setenv("FACTPULL_DMT", "/no/such/dmt")

    rc = build_task.main(["build", "--workspace", str(w)], repo_root=repo_root())
    out, err = capsys.readouterr()

    assert rc == 3
    assert err.startswith("factpull: ")