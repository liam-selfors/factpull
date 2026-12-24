# hotdocs-criterion: sha256:8c7820e40812633ff149caf49402c415790ca2e3363c7fced939ed503b3a9e41
import hashlib
import json
import os
import stat
import sys

import duckdb

import build_task


FOUR = ["compile", "plan", "apply", "test"]
NOTHING = "Nothing changed since the last build"


def read_log(log_path):
    if not os.path.exists(log_path):
        return []
    with open(log_path, encoding="utf-8") as f:
        return [line.strip() for line in f if line.strip()]


def write_fake_dmt(tmp_path, log_path, template_path):
    script_path = str(tmp_path / "fake_dmt.py")
    lines = [
        "#!" + sys.executable,
        "import os",
        "import shutil",
        "import sys",
        "LOG = " + repr(str(log_path)),
        "TEMPLATE = " + repr(str(template_path)),
        "cmd = sys.argv[1] if len(sys.argv) > 1 else ''",
        "with open(LOG, 'a', encoding='utf-8') as f:",
        "    f.write(cmd + '\\n')",
        "if cmd == 'apply' and os.path.exists(TEMPLATE):",
        "    target = None",
        "    if os.path.exists('profiles.yml'):",
        "        with open('profiles.yml', encoding='utf-8') as f:",
        "            for line in f:",
        "                s = line.strip()",
        "                if s.startswith('path:'):",
        "                    v = s[len('path:'):].strip()",
        "                    if len(v) >= 2 and v[0] == v[-1] and v[0] in ('\"', \"'\"):",
        "                        v = v[1:-1]",
        "                    target = v",
        "    if target:",
        "        shutil.copyfile(TEMPLATE, target)",
        "if cmd == 'test':",
        "    print('Tests: 1 passed, 0 failed, 0 errored')",
        "sys.exit(0)",
    ]
    with open(script_path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")
    os.chmod(script_path, os.stat(script_path).st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return script_path


def test_ac_build_013_up_to_date_and_rebuild_triggers(tmp_path, monkeypatch, capsys):
    w = tmp_path / "w"
    sources = w / "sources"
    sources.mkdir(parents=True)
    csv_path = sources / "t.csv"
    with open(csv_path, "w", encoding="utf-8", newline="") as f:
        f.write("id\n1\n")

    duckdb_path = str(tmp_path / "out.duckdb")
    toml_path = w / "factpull.toml"
    toml_text = (
        "[sources]\n"
        "paths = [\"sources\"]\n"
        "\n"
        "[model]\n"
        "provider = \"none\"\n"
        "\n"
        "[output]\n"
        "duckdb_path = " + json.dumps(duckdb_path) + "\n"
    )
    with open(toml_path, "w", encoding="utf-8", newline="") as f:
        f.write(toml_text)

    template_path = tmp_path / "template.duckdb"
    con = duckdb.connect(str(template_path))
    try:
        con.execute("CREATE TABLE main.t (id INTEGER)")
    finally:
        con.close()

    log_path = tmp_path / "dmt.log"
    dmt = write_fake_dmt(tmp_path, log_path, template_path)
    monkeypatch.setenv("FACTPULL_DMT", dmt)

    ws = str(w)

    # First build
    rc = build_task.main(["build", "--workspace", ws])
    out1 = capsys.readouterr()
    assert rc == 0, out1.err
    assert read_log(log_path) == FOUR

    # Second build: up to date
    rc = build_task.main(["build", "--workspace", ws])
    out2 = capsys.readouterr()
    assert rc == 0, out2.err
    assert out2.out == NOTHING + "\n"
    assert read_log(log_path) == FOUR

    build_json = w / ".factpull" / "build.json"
    with open(build_json, encoding="utf-8") as f:
        doc = json.load(f)
    assert isinstance(doc, dict)
    with open(toml_path, "rb") as f:
        expected_sha = hashlib.sha256(f.read()).hexdigest()
    assert doc["config_sha256"] == expected_sha

    # --force
    rc = build_task.main(["build", "--force", "--workspace", ws])
    out3 = capsys.readouterr()
    assert rc == 0, out3.err
    assert read_log(log_path) == FOUR * 2

    # Changed source
    with open(csv_path, "w", encoding="utf-8", newline="") as f:
        f.write("id\n1\n2\n")
    rc = build_task.main(["build", "--workspace", ws])
    out4 = capsys.readouterr()
    assert rc == 0, out4.err
    assert read_log(log_path) == FOUR * 3

    # Changed config
    with open(toml_path, "a", encoding="utf-8", newline="") as f:
        f.write("# a comment\n")
    rc = build_task.main(["build", "--workspace", ws])
    out5 = capsys.readouterr()
    assert rc == 0, out5.err
    assert read_log(log_path) == FOUR * 4

    # Changed ledger
    ledger = w / ".factpull" / "ledger"
    ledger.mkdir(parents=True, exist_ok=True)
    with open(ledger / "notes.txt", "w", encoding="utf-8", newline="") as f:
        f.write("x")
    rc = build_task.main(["build", "--workspace", ws])
    out6 = capsys.readouterr()
    assert rc == 0, out6.err
    assert read_log(log_path) == FOUR * 5

    # Further build: up to date again
    rc = build_task.main(["build", "--workspace", ws])
    out7 = capsys.readouterr()
    assert rc == 0, out7.err
    assert NOTHING in out7.out
    assert read_log(log_path) == FOUR * 5