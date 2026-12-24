# hotdocs-criterion: sha256:aea6fde8d4e132094e6f8e7caebc04c79e1bebea0cc3e0a818768376b7912d49
import os
import stat
import sys

import build_task


def make_fake_dmt(tmp_path, compile_fails=False):
    log = str(tmp_path / "dmt.log")
    template = str(tmp_path / "template.duckdb")
    script = tmp_path / "fake_dmt.py"
    lines = [
        "#!" + sys.executable,
        "import os",
        "import shutil",
        "import sys",
        "args = sys.argv[1:]",
        "cmd = args[0] if args else ''",
        "with open(" + repr(log) + ", 'a', encoding='utf-8') as f:",
        "    f.write(cmd + '\\n')",
        "if cmd == 'apply' and os.path.exists(" + repr(template) + "):",
        "    target = None",
        "    if os.path.exists('profiles.yml'):",
        "        with open('profiles.yml', encoding='utf-8') as pf:",
        "            for line in pf:",
        "                s = line.strip()",
        "                if s.startswith('path:'):",
        "                    p = s[5:].strip()",
        "                    if p[:1] in ('\"', \"'\") and len(p) >= 2:",
        "                        p = p[1:-1]",
        "                    target = p",
        "                    break",
        "    if target:",
        "        shutil.copyfile(" + repr(template) + ", target)",
    ]
    if compile_fails:
        lines += [
            "if cmd == 'compile':",
            "    print('models/factpull.yml:3: error E104: bad thing')",
            "    sys.exit(1)",
        ]
    lines += [
        "if cmd == 'test':",
        "    print('Tests: 1 passed, 0 failed, 0 errored')",
        "sys.exit(0)",
    ]
    script.write_text("\n".join(lines) + "\n", encoding="utf-8")
    script.chmod(script.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return str(script), log


def make_workspace(tmp_path, files):
    w = tmp_path / "ws"
    sources = w / "sources"
    sources.mkdir(parents=True)
    for name, text in files.items():
        (sources / name).write_text(text, encoding="utf-8")
    duckdb_path = str(tmp_path / "factpull.duckdb")
    toml = (
        "[sources]\n"
        "paths = [\"sources\"]\n"
        "\n"
        "[model]\n"
        "provider = \"none\"\n"
        "\n"
        "[output]\n"
        "duckdb_path = " + repr(duckdb_path).replace("'", "\"") + "\n"
    )
    (w / "factpull.toml").write_text(toml, encoding="utf-8")
    return str(w)


def test_compile_failure_stops_build(tmp_path, monkeypatch, capsys):
    w = make_workspace(tmp_path, {"t.csv": "id\n1\n"})
    dmt, log = make_fake_dmt(tmp_path, compile_fails=True)
    monkeypatch.setenv("FACTPULL_DMT", dmt)
    capsys.readouterr()
    rc = build_task.main(["build", "--workspace", w])
    out, err = capsys.readouterr()
    assert rc == 1
    assert "factpull: dmt compile failed (exit 1)" in err
    assert "  models/factpull.yml:3: error E104: bad thing" in err
    with open(log, encoding="utf-8") as f:
        assert f.read().splitlines() == ["compile"]
    out_lines = out.splitlines()
    assert len(out_lines) >= 2
    assert out_lines[0] == "Read 1 table(s) from 1 source(s); skipped 0 source(s) of other kinds"
    assert out_lines[1].startswith("Model: 1 entities, 0 relationships -> ")


def test_no_table_or_conversation_sources(tmp_path, monkeypatch, capsys):
    w = make_workspace(tmp_path, {"memo.md": "# Memo\n\nSome notes.\n"})
    dmt, log = make_fake_dmt(tmp_path)
    monkeypatch.setenv("FACTPULL_DMT", dmt)
    capsys.readouterr()
    rc = build_task.main(["build", "--workspace", w])
    out, err = capsys.readouterr()
    assert rc == 1
    assert "factpull: no table or conversation sources found" in err


def test_dmt_not_found(tmp_path, monkeypatch, capsys):
    w = make_workspace(tmp_path, {"t.csv": "id\n1\n"})
    monkeypatch.setenv("FACTPULL_DMT", "/no/such/dmt")
    capsys.readouterr()
    rc = build_task.main(["build", "--workspace", w])
    out, err = capsys.readouterr()
    assert rc == 3
    assert err.startswith("factpull: ")