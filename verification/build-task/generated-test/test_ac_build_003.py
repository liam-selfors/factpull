# hotdocs-criterion: sha256:366c9240e8fc76c102f70cf6f551cf1c1ea66a0bb85190cd6ff3fc8a44d17cdc
import json
import os
import stat
import sys

import build_task


def make_fake_dmt(tmp_path, compile_fails):
    log_path = tmp_path / "dmt.log"
    template = tmp_path / "template.duckdb"
    script = tmp_path / "fake_dmt.py"
    lines = []
    lines.append("#!" + sys.executable)
    lines.append("import os, sys, shutil")
    lines.append("log = " + repr(str(log_path)))
    lines.append("template = " + repr(str(template)))
    lines.append("arg = sys.argv[1] if len(sys.argv) > 1 else ''")
    lines.append("with open(log, 'a', encoding='utf-8') as f:")
    lines.append("    f.write(arg + '\\n')")
    lines.append("if arg == 'apply' and os.path.exists(template):")
    lines.append("    target = None")
    lines.append("    with open('profiles.yml', encoding='utf-8') as pf:")
    lines.append("        for line in pf:")
    lines.append("            s = line.strip()")
    lines.append("            if s.startswith('path:'):")
    lines.append("                target = s[len('path:'):].strip().strip(\"'\").strip('\"')")
    lines.append("    if target:")
    lines.append("        shutil.copyfile(template, target)")
    if compile_fails:
        lines.append("if arg == 'compile':")
        lines.append("    print(" + repr("models/factpull.yml:3: error E104: bad thing") + ")")
        lines.append("    sys.exit(1)")
    lines.append("if arg == 'plan':")
    lines.append("    os.makedirs('target', exist_ok=True)")
    lines.append("    with open(os.path.join('target', 'plan.json'), 'w', encoding='utf-8') as pf:")
    lines.append("        pf.write('{\"steps\": []}')")
    lines.append("if arg == 'test':")
    lines.append("    print(" + repr("Tests: 1 passed, 0 failed, 0 errored") + ")")
    lines.append("sys.exit(0)")
    script.write_text("\n".join(lines) + "\n", encoding="utf-8")
    script.chmod(script.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return script, log_path


def make_workspace(tmp_path, files):
    w = tmp_path / "w"
    (w / "sources").mkdir(parents=True)
    toml = (
        "[sources]\n"
        + "paths = [\"sources\"]\n"
        + "\n"
        + "[model]\n"
        + "provider = \"none\"\n"
        + "\n"
        + "[output]\n"
        + "duckdb_path = " + json.dumps(str(tmp_path / "out.duckdb")) + "\n"
    )
    (w / "factpull.toml").write_text(toml, encoding="utf-8")
    for name, text in files.items():
        (w / "sources" / name).write_text(text, encoding="utf-8")
    return str(w)


def test_compile_failure_reports_diagnostics_and_stops(tmp_path, monkeypatch, capsys):
    script, log_path = make_fake_dmt(tmp_path, compile_fails=True)
    monkeypatch.setenv("FACTPULL_DMT", str(script))
    w = make_workspace(tmp_path, {"t.csv": "id\n1\n"})

    rc = build_task.main(["build", "--workspace", w])
    out, err = capsys.readouterr()

    assert rc == 1
    assert "factpull: dmt compile failed (exit 1)" in err
    assert "  models/factpull.yml:3: error E104: bad thing" in err
    logged = log_path.read_text(encoding="utf-8").splitlines()
    assert logged == ["compile"]
    out_lines = out.splitlines()
    assert len(out_lines) >= 2, out
    assert out_lines[0] == "Read 1 table(s) from 1 source(s); skipped 0 source(s) of other kinds"
    assert out_lines[1].startswith("Model: 1 entities, 0 relationships -> ")


def test_no_table_or_conversation_sources(tmp_path, monkeypatch, capsys):
    script, log_path = make_fake_dmt(tmp_path, compile_fails=False)
    monkeypatch.setenv("FACTPULL_DMT", str(script))
    w = make_workspace(tmp_path, {"memo.md": "# Memo\n\nSome notes.\n"})

    rc = build_task.main(["build", "--workspace", w])
    out, err = capsys.readouterr()

    assert rc == 1
    assert "factpull: no table or conversation sources found" in err


def test_dmt_not_found_returns_3(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("FACTPULL_DMT", "/no/such/dmt")
    w = make_workspace(tmp_path, {"t.csv": "id\n1\n"})

    rc = build_task.main(["build", "--workspace", w])
    out, err = capsys.readouterr()

    assert rc == 3
    assert err.startswith("factpull: "), err