# hotdocs-criterion: sha256:244c0f6f8d9f40fc64a324aa52e13b5e45c4331576ff571ea3ab0c84506c8894
import os
import stat
import sys

import build_task


def make_workspace(tmp_path, files):
    w = tmp_path / "ws"
    sources = w / "sources"
    sources.mkdir(parents=True)
    duckdb_path = str(tmp_path / "factpull.duckdb")
    toml = (
        "[model]\n"
        + "provider = " + '"none"' + "\n"
        + "\n"
        + "[output]\n"
        + "duckdb_path = " + repr(duckdb_path) + "\n"
    )
    (w / "factpull.toml").write_text(toml, encoding="utf-8")
    for name, text in files.items():
        (sources / name).write_text(text, encoding="utf-8")
    return str(w)


def make_fake_dmt(tmp_path, fail_compile):
    log = str(tmp_path / "dmt.log")
    template = str(tmp_path / "template.duckdb")
    script = tmp_path / "fake_dmt"
    src = (
        "#!" + sys.executable + "\n"
        + "import os\n"
        + "import shutil\n"
        + "import sys\n"
        + "LOG = " + repr(log) + "\n"
        + "TEMPLATE = " + repr(template) + "\n"
        + "FAIL_COMPILE = " + repr(bool(fail_compile)) + "\n"
        + "arg = sys.argv[1] if len(sys.argv) > 1 else ''\n"
        + "with open(LOG, 'a', encoding='utf-8') as f:\n"
        + "    f.write(arg + '\\n')\n"
        + "if arg == 'compile' and FAIL_COMPILE:\n"
        + "    print('models/factpull.yml:3: error E104: bad thing')\n"
        + "    sys.exit(1)\n"
        + "if arg == 'plan':\n"
        + "    os.makedirs('target', exist_ok=True)\n"
        + "    with open(os.path.join('target', 'plan.json'), 'w', encoding='utf-8') as f:\n"
        + "        f.write('{\"steps\": []}')\n"
        + "if arg == 'apply' and os.path.exists(TEMPLATE):\n"
        + "    dest = None\n"
        + "    if os.path.exists('profiles.yml'):\n"
        + "        with open('profiles.yml', encoding='utf-8') as f:\n"
        + "            for line in f:\n"
        + "                s = line.strip()\n"
        + "                if s.startswith('path:'):\n"
        + "                    dest = s[len('path:'):].strip().strip(chr(39)).strip(chr(34))\n"
        + "                    break\n"
        + "    if dest:\n"
        + "        shutil.copyfile(TEMPLATE, dest)\n"
        + "if arg == 'test':\n"
        + "    print('Tests: 1 passed, 0 failed, 0 errored')\n"
        + "sys.exit(0)\n"
    )
    script.write_text(src, encoding="utf-8")
    os.chmod(str(script), os.stat(str(script)).st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return str(script), log


def test_compile_failure_reports_diagnostic_and_stops(tmp_path, monkeypatch, capsys):
    w = make_workspace(tmp_path, {"t.csv": "id\n1\n"})
    dmt, log = make_fake_dmt(tmp_path, fail_compile=True)
    monkeypatch.setenv("FACTPULL_DMT", dmt)

    code = build_task.main(["build", "--workspace", w])
    out, err = capsys.readouterr()

    assert code == 1
    assert "factpull: dmt compile failed (exit 1)" in err
    assert "  models/factpull.yml:3: error E104: bad thing" in err

    with open(log, encoding="utf-8") as f:
        logged = [line for line in f.read().splitlines() if line != ""]
    assert logged == ["compile"]

    lines = out.splitlines()
    assert len(lines) >= 2
    assert lines[0] == "Read 1 table(s) from 1 source(s); skipped 0 source(s) of other kinds"
    assert lines[1].startswith("Model: 1 entities, 0 relationships -> ")


def test_no_table_or_conversation_sources(tmp_path, monkeypatch, capsys):
    w = make_workspace(tmp_path, {"memo.md": "# Memo\n\nSome notes.\n"})
    dmt, log = make_fake_dmt(tmp_path, fail_compile=False)
    monkeypatch.setenv("FACTPULL_DMT", dmt)

    code = build_task.main(["build", "--workspace", w])
    out, err = capsys.readouterr()

    assert code == 1
    assert "factpull: no table or conversation sources found" in err


def test_dmt_not_found_returns_3(tmp_path, monkeypatch, capsys):
    w = make_workspace(tmp_path, {"t.csv": "id\n1\n"})
    monkeypatch.setenv("FACTPULL_DMT", "/no/such/dmt")

    code = build_task.main(["build", "--workspace", w])
    out, err = capsys.readouterr()

    assert code == 3
    assert err.startswith("factpull: ")