# hotdocs-criterion: sha256:67758b41fe8619ef21a883063f6d59f80986f64c8ab791fedb13a385c18c1b91
import os
import stat
import sys

import duckdb

import build_task


def _write_fake_dmt(tmp_path, log_path, template_path):
    script_path = tmp_path / "fake_dmt.py"
    source = (
        "#!" + sys.executable + "\n"
        "import os\n"
        "import shutil\n"
        "import sys\n"
        "LOG = " + repr(str(log_path)) + "\n"
        "TEMPLATE = " + repr(str(template_path)) + "\n"
        "args = sys.argv[1:]\n"
        "with open(LOG, 'a', encoding='utf-8') as f:\n"
        "    f.write(' '.join(args) + '\\n')\n"
        "if args and args[0] == 'apply' and os.path.exists(TEMPLATE):\n"
        "    target = None\n"
        "    if os.path.exists('profiles.yml'):\n"
        "        with open('profiles.yml', encoding='utf-8') as f:\n"
        "            for line in f:\n"
        "                s = line.strip()\n"
        "                if s.startswith('path:'):\n"
        "                    target = s[len('path:'):].strip().strip(\"'\").strip('\"')\n"
        "    if target:\n"
        "        shutil.copyfile(TEMPLATE, target)\n"
        "if args and args[0] == 'test':\n"
        "    print('Tests: 1 passed, 0 failed, 0 errored')\n"
        "sys.exit(0)\n"
    )
    script_path.write_text(source, encoding="utf-8")
    mode = os.stat(script_path).st_mode
    os.chmod(script_path, mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return script_path


def test_ac_build_009_runs_dmt_commands_in_order(tmp_path, monkeypatch):
    w = tmp_path / "w"
    sources = w / "sources"
    sources.mkdir(parents=True)
    (sources / "t.csv").write_text("id\n1\n", encoding="utf-8")

    duckdb_path = tmp_path / "factpull.duckdb"
    toml = (
        "[sources]\n"
        "paths = [\"sources\"]\n"
        "\n"
        "[output]\n"
        "duckdb_path = " + repr(str(duckdb_path)) + "\n"
    )
    (w / "factpull.toml").write_text(toml, encoding="utf-8")

    template_path = tmp_path / "template.duckdb"
    con = duckdb.connect(str(template_path))
    try:
        con.execute("CREATE TABLE t (id BIGINT)")
    finally:
        con.close()

    log_path = tmp_path / "dmt.log"
    fake = _write_fake_dmt(tmp_path, log_path, template_path)
    monkeypatch.setenv("FACTPULL_DMT", str(fake))

    rc = build_task.main(["build", "--workspace", str(w)])

    assert rc == 0
    assert log_path.exists()
    lines = log_path.read_text(encoding="utf-8").splitlines()
    assert lines == ["compile", "plan", "apply --allow-destructive", "test"]