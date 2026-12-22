# hotdocs-criterion: sha256:70b51d245aa1a97bd1723b54696ce4004c7d0e50b4250ef5e3c77513d4aebeae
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
        "duckdb_path = " + repr(duckdb_path).replace("'", '"') + "\n"
    )
    # Use a TOML basic string; escape backslashes for safety.
    toml = (
        "[model]\n"
        "provider = \"none\"\n"
        "\n"
        "[output]\n"
        "duckdb_path = \"" + duckdb_path.replace("\\", "\\\\").replace('"', '\\"') + "\"\n"
    )
    (w / "factpull.toml").write_text(toml, encoding="utf-8")
    for name, text in files.items():
        (w / "sources" / name).write_text(text, encoding="utf-8")
    return str(w)


def make_fake_dmt(tmp_path, compile_output=None, compile_exit=0):
    log_path = str(tmp_path / "dmt.log")
    template = str(tmp_path / "template.duckdb")
    script_path = tmp_path / "fake_dmt.py"
    src = (
        "#!" + sys.executable + "\n"
        "import os\n"
        "import shutil\n"
        "import sys\n"
        "arg = sys.argv[1] if len(sys.argv) > 1 else ''\n"
        "with open(" + repr(log_path) + ", 'a', encoding='utf-8') as f:\n"
        "    f.write(arg + '\\n')\n"
        "if arg == 'apply' and os.path.exists(" + repr(template) + "):\n"
        "    target = None\n"
        "    if os.path.exists('profiles.yml'):\n"
        "        with open('profiles.yml', encoding='utf-8') as pf:\n"
        "            for line in pf:\n"
        "                s = line.strip()\n"
        "                if s.startswith('path:'):\n"
        "                    v = s[len('path:'):].strip()\n"
        "                    if len(v) >= 2 and v[0] == v[-1] and v[0] in '\\'\"':\n"
        "                        v = v[1:-1]\n"
        "                    target = v\n"
        "                    break\n"
        "    if target:\n"
        "        shutil.copyfile(" + repr(template) + ", target)\n"
        "if arg == 'compile' and " + repr(compile_output) + " is not None:\n"
        "    print(" + repr(compile_output) + ")\n"
        "    sys.exit(" + repr(compile_exit) + ")\n"
        "if arg == 'test':\n"
        "    print('Tests: 1 passed, 0 failed, 0 errored')\n"
        "sys.exit(0)\n"
    )
    script_path.write_text(src, encoding="utf-8")
    os.chmod(str(script_path), os.stat(str(script_path)).st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return str(script_path), log_path


def test_dmt_compile_failure_stops_build(tmp_path, monkeypatch, capsys):
    w = make_workspace(tmp_path, {"t.csv": "id\n1\n"})
    dmt, log_path = make_fake_dmt(
        tmp_path,
        compile_output="models/factpull.yml:3: error E104: bad thing",
        compile_exit=1,
    )
    monkeypatch.setenv("FACTPULL_DMT", dmt)

    rc = build_task.main(["build", "--workspace", w])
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
    w = make_workspace(tmp_path, {"memo.md": "# Memo\n\nSome text.\n"})
    dmt, _log_path = make_fake_dmt(tmp_path)
    monkeypatch.setenv("FACTPULL_DMT", dmt)

    rc = build_task.main(["build", "--workspace", w])
    _out, err = capsys.readouterr()

    assert rc == 1
    assert "factpull: no table or conversation sources found" in err


def test_dmt_not_found_returns_3(tmp_path, monkeypatch, capsys):
    w = make_workspace(tmp_path, {"t.csv": "id\n1\n"})
    monkeypatch.setenv("FACTPULL_DMT", "/no/such/dmt")

    rc = build_task.main(["build", "--workspace", w])
    _out, err = capsys.readouterr()

    assert rc == 3
    assert err.startswith("factpull: ")