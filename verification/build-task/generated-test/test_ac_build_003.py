# hotdocs-criterion: sha256:587b327665d61792e41f857132676ff30f698385aaa51c73fda02cd601da622c
import os
import stat
import sys

import build_task


def make_workspace(tmp_path, files):
    ws = tmp_path / "ws"
    src = ws / "sources"
    src.mkdir(parents=True)
    for name, text in files.items():
        (src / name).write_text(text, encoding="utf-8")
    duckdb_path = str(tmp_path / "out" / "factpull.duckdb")
    os.makedirs(os.path.dirname(duckdb_path), exist_ok=True)
    toml = (
        "[sources]\n"
        "paths = [\"sources\"]\n"
        "\n"
        "[model]\n"
        "provider = \"none\"\n"
        "\n"
        "[output]\n"
        "duckdb_path = " + '"' + duckdb_path.replace("\\", "\\\\") + '"' + "\n"
    )
    (ws / "factpull.toml").write_text(toml, encoding="utf-8")
    return str(ws)


def make_fake_dmt(tmp_path, compile_fails=False):
    log_path = str(tmp_path / "dmt.log")
    template = str(tmp_path / "template.duckdb")
    script_path = str(tmp_path / "fake_dmt")
    lines = [
        "#!" + sys.executable,
        "import os, shutil, sys",
        "LOG = " + repr(log_path),
        "TEMPLATE = " + repr(template),
        "arg = sys.argv[1] if len(sys.argv) > 1 else ''",
        "with open(LOG, 'a', encoding='utf-8') as f:",
        "    f.write(arg + '\\n')",
        "if arg == 'apply' and os.path.exists(TEMPLATE):",
        "    target = None",
        "    if os.path.exists('profiles.yml'):",
        "        with open('profiles.yml', encoding='utf-8') as pf:",
        "            for line in pf:",
        "                s = line.strip()",
        "                if s.startswith('path:'):",
        "                    target = s[len('path:'):].strip().strip('\"').strip(\"'\")",
        "                    break",
        "    if target:",
        "        shutil.copyfile(TEMPLATE, target)",
    ]
    if compile_fails:
        lines += [
            "if arg == 'compile':",
            "    print(" + repr("models/factpull.yml:3: error E104: bad thing") + ")",
            "    sys.exit(1)",
        ]
    lines += [
        "if arg == 'test':",
        "    print(" + repr("Tests: 1 passed, 0 failed, 0 errored") + ")",
        "sys.exit(0)",
    ]
    with open(script_path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")
    os.chmod(script_path, os.stat(script_path).st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return script_path, log_path


def read_log(log_path):
    if not os.path.exists(log_path):
        return []
    with open(log_path, encoding="utf-8") as f:
        return [line.rstrip("\n") for line in f if line.strip()]


def test_compile_failure_reports_diagnostics_and_stops(tmp_path, monkeypatch, capsys):
    ws = make_workspace(tmp_path, {"t.csv": "id\n1\n"})
    dmt, log_path = make_fake_dmt(tmp_path, compile_fails=True)
    monkeypatch.setenv("FACTPULL_DMT", dmt)

    code = build_task.main(["build", "--workspace", ws])
    out, err = capsys.readouterr()

    assert code == 1, (out, err)
    assert "factpull: dmt compile failed (exit 1)" in err
    assert "  models/factpull.yml:3: error E104: bad thing" in err
    assert read_log(log_path) == ["compile"]
    out_lines = out.splitlines()
    assert len(out_lines) >= 2, out
    assert out_lines[0] == "Read 1 table(s) from 1 source(s); skipped 0 source(s) of other kinds"
    assert out_lines[1].startswith("Model: 1 entities, 0 relationships -> ")


def test_no_table_or_conversation_sources(tmp_path, monkeypatch, capsys):
    ws = make_workspace(tmp_path, {"memo.md": "# Memo\n\nSome text.\n"})
    dmt, log_path = make_fake_dmt(tmp_path)
    monkeypatch.setenv("FACTPULL_DMT", dmt)

    code = build_task.main(["build", "--workspace", ws])
    out, err = capsys.readouterr()

    assert code == 1, (out, err)
    assert "factpull: no table or conversation sources found" in err


def test_dmt_not_found_returns_3(tmp_path, monkeypatch, capsys):
    ws = make_workspace(tmp_path, {"t.csv": "id\n1\n"})
    monkeypatch.setenv("FACTPULL_DMT", "/no/such/dmt")

    code = build_task.main(["build", "--workspace", ws])
    out, err = capsys.readouterr()

    assert code == 3, (out, err)
    assert err.startswith("factpull: "), err