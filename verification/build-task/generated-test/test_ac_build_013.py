# hotdocs-criterion: sha256:c65d3c63de3bbae36178ab94983ff2d3ca261ee36ae63c00986bcad9743e35e9
import hashlib
import json
import os
import stat
import sys

import duckdb

import build_task


FOUR = ["compile", "plan", "apply", "test"]
NOTHING = "Nothing changed since the last build"


def _write_fake_dmt(tmp_path, log_path, template_path):
    script = tmp_path / "fake_dmt.py"
    src = (
        "#!" + sys.executable + "\n"
        "import os\n"
        "import shutil\n"
        "import sys\n"
        "LOG = " + repr(str(log_path)) + "\n"
        "TEMPLATE = " + repr(str(template_path)) + "\n"
        "cmd = sys.argv[1] if len(sys.argv) > 1 else ''\n"
        "with open(LOG, 'a', encoding='utf-8') as f:\n"
        "    f.write(cmd + '\\n')\n"
        "if cmd == 'apply' and os.path.exists(TEMPLATE):\n"
        "    target = None\n"
        "    with open('profiles.yml', encoding='utf-8') as f:\n"
        "        for line in f:\n"
        "            s = line.strip()\n"
        "            if s.startswith('path:'):\n"
        "                target = s[len('path:'):].strip().strip(\"'\").strip('\"')\n"
        "    if target:\n"
        "        shutil.copyfile(TEMPLATE, target)\n"
        "if cmd == 'test':\n"
        "    print('Tests: 1 passed, 0 failed, 0 errored')\n"
        "sys.exit(0)\n"
    )
    script.write_text(src, encoding="utf-8")
    script.chmod(script.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return script


def _read_log(log_path):
    if not log_path.exists():
        return []
    return [line for line in log_path.read_text(encoding="utf-8").splitlines() if line != ""]


def _sha256_file(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def test_ac_build_013_rebuilds_only_when_something_changed(tmp_path, monkeypatch, capsys):
    w = tmp_path / "ws"
    (w / "sources").mkdir(parents=True)
    csv_path = w / "sources" / "t.csv"
    csv_path.write_bytes(b"id\n1\n")

    duckdb_path = tmp_path / "factpull.duckdb"
    toml_path = w / "factpull.toml"
    toml_path.write_text(
        "[sources]\n"
        "paths = [" + json.dumps("sources") + "]\n"
        "\n"
        "[model]\n"
        "provider = " + json.dumps("none") + "\n"
        "\n"
        "[output]\n"
        "duckdb_path = " + json.dumps(str(duckdb_path)) + "\n"
        "target = " + json.dumps("duckdb") + "\n",
        encoding="utf-8",
    )

    template = tmp_path / "template.duckdb"
    con = duckdb.connect(str(template))
    try:
        con.execute("CREATE TABLE main.t (id INTEGER)")
    finally:
        con.close()

    log_path = tmp_path / "dmt.log"
    fake = _write_fake_dmt(tmp_path, log_path, template)
    monkeypatch.setenv("FACTPULL_DMT", str(fake))

    ws = str(w)

    # First build runs in full.
    rc = build_task.main(["build", "--workspace", ws])
    out1 = capsys.readouterr()
    assert rc == 0, out1.out + out1.err
    assert _read_log(log_path) == FOUR

    # Second build is up to date.
    rc = build_task.main(["build", "--workspace", ws])
    out2 = capsys.readouterr()
    assert rc == 0, out2.out + out2.err
    assert out2.out.splitlines() == [NOTHING]
    assert _read_log(log_path) == FOUR

    build_json = w / ".factpull" / "build.json"
    assert build_json.is_file()
    data = json.loads(build_json.read_text(encoding="utf-8"))
    assert isinstance(data, dict)
    assert data["config_sha256"] == _sha256_file(toml_path)

    # --force runs again.
    rc = build_task.main(["build", "--force", "--workspace", ws])
    out3 = capsys.readouterr()
    assert rc == 0, out3.out + out3.err
    assert _read_log(log_path) == FOUR * 2

    # A changed source runs again.
    csv_path.write_bytes(b"id\n1\n2\n")
    rc = build_task.main(["build", "--workspace", ws])
    out4 = capsys.readouterr()
    assert rc == 0, out4.out + out4.err
    assert _read_log(log_path) == FOUR * 3

    # A changed config runs again.
    with open(toml_path, "a", encoding="utf-8") as f:
        f.write("# a comment\n")
    rc = build_task.main(["build", "--workspace", ws])
    out5 = capsys.readouterr()
    assert rc == 0, out5.out + out5.err
    assert _read_log(log_path) == FOUR * 4

    # A changed ledger runs again.
    ledger_dir = w / ".factpull" / "ledger"
    ledger_dir.mkdir(parents=True, exist_ok=True)
    (ledger_dir / "notes.txt").write_bytes(b"x")
    rc = build_task.main(["build", "--workspace", ws])
    out6 = capsys.readouterr()
    assert rc == 0, out6.out + out6.err
    assert _read_log(log_path) == FOUR * 5

    # And then it is up to date again.
    rc = build_task.main(["build", "--workspace", ws])
    out7 = capsys.readouterr()
    assert rc == 0, out7.out + out7.err
    assert NOTHING in out7.out
    assert _read_log(log_path) == FOUR * 5