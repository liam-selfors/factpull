# hotdocs-criterion: sha256:a01bfd98e2c5c4dc2c86733f726f3904c5a0ec28290c27e67f13e4c9c149d108
import hashlib
import json
import os
import stat
import sys

import build_task


NOTHING = "Nothing changed since the last build"
FOUR = ["compile", "plan", "apply", "test"]


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _write_fake_dmt(tmp_path, log_path, template_path):
    script = tmp_path / "fake_dmt.py"
    src = (
        "#!" + sys.executable + "\n"
        "import os\n"
        "import shutil\n"
        "import sys\n"
        "LOG = " + repr(str(log_path)) + "\n"
        "TEMPLATE = " + repr(str(template_path)) + "\n"
        "arg = sys.argv[1] if len(sys.argv) > 1 else ''\n"
        "with open(LOG, 'a', encoding='utf-8') as fh:\n"
        "    fh.write(arg + '\\n')\n"
        "def _profile_path():\n"
        "    with open('profiles.yml', encoding='utf-8') as fh:\n"
        "        for line in fh:\n"
        "            s = line.strip()\n"
        "            if s.startswith('path:'):\n"
        "                v = s[len('path:'):].strip()\n"
        "                if len(v) >= 2 and v[0] == \"'\" and v[-1] == \"'\":\n"
        "                    v = v[1:-1].replace(\"''\", \"'\")\n"
        "                elif len(v) >= 2 and v[0] == '\"' and v[-1] == '\"':\n"
        "                    v = v[1:-1]\n"
        "                return v\n"
        "    return None\n"
        "if arg == 'apply' and os.path.exists(TEMPLATE):\n"
        "    target = _profile_path()\n"
        "    if target:\n"
        "        shutil.copyfile(TEMPLATE, target)\n"
        "if arg == 'test':\n"
        "    print('Tests: 1 passed, 0 failed, 0 errored')\n"
        "sys.exit(0)\n"
    )
    script.write_text(src, encoding="utf-8")
    script.chmod(script.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return script


def _log(log_path):
    if not log_path.exists():
        return []
    return [line for line in log_path.read_text(encoding="utf-8").splitlines() if line != ""]


def test_ac_build_013_up_to_date_and_rebuild_triggers(tmp_path, monkeypatch, capsys):
    import duckdb

    repo_root = tmp_path / "repo"
    repo_root.mkdir()

    w = tmp_path / "w"
    (w / "sources").mkdir(parents=True)
    csv_path = w / "sources" / "t.csv"
    csv_path.write_bytes(b"id\n1\n")

    db_path = tmp_path / "factpull.duckdb"
    toml_text = (
        "[model]\n"
        "provider = \"none\"\n"
        "\n"
        "[output]\n"
        "duckdb_path = " + repr(str(db_path)) + "\n"
    )
    toml_path = w / "factpull.toml"
    toml_path.write_text(toml_text, encoding="utf-8")

    template_path = tmp_path / "template.duckdb"
    con = duckdb.connect(str(template_path))
    try:
        con.execute("CREATE TABLE main.t (id INTEGER)")
    finally:
        con.close()

    log_path = tmp_path / "dmt.log"
    script = _write_fake_dmt(tmp_path, log_path, template_path)
    monkeypatch.setenv(build_task.DMT_ENV, str(script))

    def run(*extra):
        argv = ["build"] + list(extra) + ["--workspace", str(w)]
        return build_task.main(argv, repo_root=str(repo_root))

    # First build
    capsys.readouterr()
    rc1 = run()
    out1 = capsys.readouterr()
    assert rc1 == 0, out1.err

    # Second build: up to date
    rc2 = run()
    out2 = capsys.readouterr()
    assert rc2 == 0, out2.err
    assert out2.out == NOTHING + "\n"
    assert _log(log_path) == FOUR

    build_json_path = w / ".factpull" / "build.json"
    data = json.loads(build_json_path.read_text(encoding="utf-8"))
    assert isinstance(data, dict)
    expected_sha = hashlib.sha256(toml_path.read_bytes()).hexdigest()
    assert data["config_sha256"] == expected_sha

    # --force
    rc3 = run("--force")
    out3 = capsys.readouterr()
    assert rc3 == 0, out3.err
    assert _log(log_path) == FOUR * 2

    # Changed source
    csv_path.write_bytes(b"id\n1\n2\n")
    rc4 = run()
    out4 = capsys.readouterr()
    assert rc4 == 0, out4.err
    assert _log(log_path) == FOUR * 3

    # Changed config
    with open(toml_path, "a", encoding="utf-8") as fh:
        fh.write("# a comment\n")
    rc5 = run()
    out5 = capsys.readouterr()
    assert rc5 == 0, out5.err
    assert _log(log_path) == FOUR * 4

    # Changed ledger
    ledger_dir = w / ".factpull" / "ledger"
    ledger_dir.mkdir(parents=True, exist_ok=True)
    (ledger_dir / "notes.txt").write_text("x", encoding="utf-8")
    rc6 = run()
    out6 = capsys.readouterr()
    assert rc6 == 0, out6.err
    assert _log(log_path) == FOUR * 5

    rc7 = run()
    out7 = capsys.readouterr()
    assert rc7 == 0, out7.err
    assert out7.out == NOTHING + "\n"