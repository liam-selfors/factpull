# hotdocs-criterion: sha256:fb01df38b80dc16328d5a2c0ff82d60179241947874ad25577753bc3e1d14433
import os
import stat
import sys

import build_task


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def make_fake_dmt(tmp_path, log_path, fail_compile=False):
    script = tmp_path / "fake_dmt.py"
    template = str(tmp_path / "template.duckdb")
    src = ""
    src += "#!" + sys.executable + "\n"
    src += "import os, re, shutil, sys\n"
    src += "arg = sys.argv[1] if len(sys.argv) > 1 else ''\n"
    src += "with open(" + repr(str(log_path)) + ", 'a', encoding='utf-8') as f:\n"
    src += "    f.write(arg + '\\n')\n"
    src += "if arg == 'apply' and os.path.exists(" + repr(template) + "):\n"
    src += "    try:\n"
    src += "        with open('profiles.yml', encoding='utf-8') as pf:\n"
    src += "            text = pf.read()\n"
    src += "        m = re.search(r'^\\s*path:\\s*(.+?)\\s*$', text, re.M)\n"
    src += "        if m:\n"
    src += "            p = m.group(1).strip()\n"
    src += "            if len(p) >= 2 and p[0] == p[-1] and p[0] in ('\"', \"'\"):\n"
    src += "                p = p[1:-1]\n"
    src += "            shutil.copyfile(" + repr(template) + ", p)\n"
    src += "    except OSError:\n"
    src += "        pass\n"
    if fail_compile:
        src += "if arg == 'compile':\n"
        src += "    print(" + repr("models/factpull.yml:3: error E104: bad thing") + ")\n"
        src += "    sys.exit(1)\n"
    src += "if arg == 'test':\n"
    src += "    print(" + repr("Tests: 1 passed, 0 failed, 0 errored") + ")\n"
    src += "sys.exit(0)\n"
    script.write_text(src, encoding="utf-8")
    os.chmod(script, os.stat(script).st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return str(script)


def make_workspace(tmp_path, files):
    w = tmp_path / "ws"
    (w / "sources").mkdir(parents=True)
    toml = ""
    toml += "[sources]\n"
    toml += 'paths = ["sources"]\n'
    toml += "\n[model]\n"
    toml += 'provider = "none"\n'
    toml += "\n[output]\n"
    toml += "duckdb_path = " + '"' + str(tmp_path / "out.duckdb").replace("\\", "/") + '"' + "\n"
    (w / "factpull.toml").write_text(toml, encoding="utf-8")
    for name, text in files.items():
        (w / "sources" / name).write_text(text, encoding="utf-8")
    return str(w)


def test_compile_failure_reports_diagnostics_and_stops(tmp_path, monkeypatch, capsys):
    log = tmp_path / "dmt.log"
    dmt = make_fake_dmt(tmp_path, log, fail_compile=True)
    monkeypatch.setenv("FACTPULL_DMT", dmt)
    w = make_workspace(tmp_path, {"t.csv": "id\n1\n"})

    rc = build_task.main(["build", "--workspace", w])
    out, err = capsys.readouterr()

    assert rc == 1, (out, err)
    assert "factpull: dmt compile failed (exit 1)" in err
    assert "  models/factpull.yml:3: error E104: bad thing" in err
    logged = log.read_text(encoding="utf-8").splitlines()
    assert logged == ["compile"]
    lines = out.splitlines()
    assert len(lines) >= 2, out
    assert lines[0] == "Read 1 table(s) from 1 source(s); skipped 0 source(s) of other kinds"
    assert lines[1].startswith("Model: 1 entities, 0 relationships -> ")


def test_no_table_or_conversation_sources(tmp_path, monkeypatch, capsys):
    log = tmp_path / "dmt.log"
    dmt = make_fake_dmt(tmp_path, log)
    monkeypatch.setenv("FACTPULL_DMT", dmt)
    w = make_workspace(tmp_path, {"memo.md": "# Memo\n\nSome notes.\n"})

    rc = build_task.main(["build", "--workspace", w])
    out, err = capsys.readouterr()

    assert rc == 1, (out, err)
    assert "factpull: no table or conversation sources found" in err


def test_dmt_not_found_returns_3(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("FACTPULL_DMT", "/no/such/dmt")
    w = make_workspace(tmp_path, {"t.csv": "id\n1\n"})

    rc = build_task.main(["build", "--workspace", w])
    out, err = capsys.readouterr()

    assert rc == 3, (out, err)
    assert err.startswith("factpull: "), err