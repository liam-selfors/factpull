# hotdocs-criterion: sha256:1f3a493664d76134b9d258aeeba5a0a71cdf57cbf5cc0b17c90be7cf0ed951be
import hashlib
import json
import os
import stat
import sys

import duckdb

import build_task


FOUR = ["compile", "plan", "apply", "test"]
NOTHING = "Nothing changed since the last build"


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def write_fake_dmt(tmp_path, log_path, template_path):
    script = tmp_path / "fake_dmt.py"
    src = (
        "#!" + sys.executable + "\n"
        "import os\n"
        "import shutil\n"
        "import sys\n"
        "LOG = " + repr(str(log_path)) + "\n"
        "TEMPLATE = " + repr(str(template_path)) + "\n"
        "arg = sys.argv[1] if len(sys.argv) > 1 else ''\n"
        "with open(LOG, 'a', encoding='utf-8') as f:\n"
        "    f.write(arg + '\\n')\n"
        "if arg == 'apply' and os.path.exists(TEMPLATE):\n"
        "    target = None\n"
        "    with open('profiles.yml', encoding='utf-8') as f:\n"
        "        for line in f:\n"
        "            s = line.strip()\n"
        "            if s.startswith('path:'):\n"
        "                target = s[len('path:'):].strip()\n"
        "                if len(target) >= 2 and target[0] == target[-1] and target[0] in '\\'\"':\n"
        "                    target = target[1:-1]\n"
        "                break\n"
        "    if target:\n"
        "        shutil.copyfile(TEMPLATE, target)\n"
        "if arg == 'test':\n"
        "    print('Tests: 1 passed, 0 failed, 0 errored')\n"
        "sys.exit(0)\n"
    )
    script.write_text(src, encoding="utf-8")
    script.chmod(script.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return script


def read_log(log_path):
    if not log_path.exists():
        return []
    return [line for line in log_path.read_text(encoding="utf-8").splitlines() if line != ""]


def test_ac_build_013(tmp_path, monkeypatch, capsys):
    w = tmp_path / "w"
    sources = w / "sources"
    sources.mkdir(parents=True)
    csv_path = sources / "t.csv"
    csv_path.write_bytes(b"id\n1\n")

    duckdb_path = tmp_path / "factpull.duckdb"
    config_path = w / "factpull.toml"
    config_path.write_text(
        "[sources]\n"
        "paths = [\"sources\"]\n"
        "\n"
        "[model]\n"
        "provider = \"none\"\n"
        "\n"
        "[output]\n"
        "duckdb_path = " + repr(str(duckdb_path)) + "\n",
        encoding="utf-8",
    )

    template = tmp_path / "template.duckdb"
    con = duckdb.connect(str(template))
    try:
        con.execute("CREATE TABLE main.t (id INTEGER)")
    finally:
        con.close()

    log_path = tmp_path / "dmt.log"
    dmt = write_fake_dmt(tmp_path, log_path, template)
    monkeypatch.setenv("FACTPULL_DMT", str(dmt))

    ws = str(w)

    # First build: runs fully.
    rc1 = build_task.main(["build", "--workspace", ws])
    out1 = capsys.readouterr()
    assert rc1 == 0, out1.err

    # Second build: nothing changed.
    rc2 = build_task.main(["build", "--workspace", ws])
    out2 = capsys.readouterr()
    assert rc2 == 0, out2.err
    assert out2.out.rstrip("\n") == NOTHING
    assert read_log(log_path) == FOUR

    build_json = w / ".factpull" / "build.json"
    assert build_json.is_file()
    data = json.loads(build_json.read_text(encoding="utf-8"))
    assert isinstance(data, dict)
    expected_sha = hashlib.sha256(config_path.read_bytes()).hexdigest()
    assert data["config_sha256"] == expected_sha

    # Forced build runs again.
    rc3 = build_task.main(["build", "--force", "--workspace", ws])
    out3 = capsys.readouterr()
    assert rc3 == 0, out3.err
    assert read_log(log_path) == FOUR * 2

    # Changed source runs again.
    csv_path.write_bytes(b"id\n1\n2\n")
    rc4 = build_task.main(["build", "--workspace", ws])
    out4 = capsys.readouterr()
    assert rc4 == 0, out4.err
    assert read_log(log_path) == FOUR * 3

    # Changed config runs again.
    with open(config_path, "a", encoding="utf-8") as f:
        f.write("# a comment\n")
    rc5 = build_task.main(["build", "--workspace", ws])
    out5 = capsys.readouterr()
    assert rc5 == 0, out5.err
    assert read_log(log_path) == FOUR * 4

    # Changed ledger runs again.
    ledger = w / ".factpull" / "ledger"
    ledger.mkdir(parents=True, exist_ok=True)
    (ledger / "notes.txt").write_text("x", encoding="utf-8")
    rc6 = build_task.main(["build", "--workspace", ws])
    out6 = capsys.readouterr()
    assert rc6 == 0, out6.err
    assert read_log(log_path) == FOUR * 5

    # And then nothing changed again.
    rc7 = build_task.main(["build", "--workspace", ws])
    out7 = capsys.readouterr()
    assert rc7 == 0, out7.err
    assert out7.out.rstrip("\n") == NOTHING
    assert read_log(log_path) == FOUR * 5