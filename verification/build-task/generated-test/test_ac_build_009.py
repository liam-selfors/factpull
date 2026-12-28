# hotdocs-criterion: sha256:eb55ec4500304777fb49f2d05e00f3bfa8865fd3cda2dc101e853dbf87c391dd
import os
import stat
import sys

import duckdb

import build_task


FAKE_DMT_BODY = (
    "args = sys.argv[1:]\n"
    "with open(LOG, 'a', encoding='utf-8') as f:\n"
    "    f.write(' '.join(args) + '\\n')\n"
    "if args and args[0] == 'apply' and os.path.exists(TEMPLATE):\n"
    "    path = None\n"
    "    if os.path.exists('profiles.yml'):\n"
    "        with open('profiles.yml', encoding='utf-8') as f:\n"
    "            for line in f:\n"
    "                s = line.strip()\n"
    "                if s.startswith('path:'):\n"
    "                    p = s[len('path:'):].strip()\n"
    "                    if len(p) >= 2 and p[0] == p[-1] and p[0] in ('\"', \"'\"):\n"
    "                        p = p[1:-1]\n"
    "                    path = p\n"
    "    if path:\n"
    "        shutil.copyfile(TEMPLATE, path)\n"
    "if args and args[0] == 'test':\n"
    "    print('Tests: 1 passed, 0 failed, 0 errored')\n"
    "sys.exit(0)\n"
)


def write_fake_dmt(tmp_path, log_path, template_path):
    script = tmp_path / "fake_dmt"
    source = (
        "#!" + sys.executable + "\n"
        + "import os\n"
        + "import shutil\n"
        + "import sys\n"
        + "LOG = " + repr(str(log_path)) + "\n"
        + "TEMPLATE = " + repr(str(template_path)) + "\n"
        + FAKE_DMT_BODY
    )
    script.write_text(source, encoding="utf-8")
    script.chmod(script.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return script


def test_ac_build_009_runs_dmt_commands_in_order(tmp_path, monkeypatch):
    w = tmp_path / "w"
    sources = w / "sources"
    sources.mkdir(parents=True)
    (sources / "t.csv").write_text("id\n1\n", encoding="utf-8")

    duckdb_path = tmp_path / "factpull.duckdb"
    toml = (
        "[sources]\n"
        + "paths = [\"sources\"]\n"
        + "\n"
        + "[output]\n"
        + "duckdb_path = " + '"' + str(duckdb_path).replace("\\", "\\\\") + '"' + "\n"
    )
    (w / "factpull.toml").write_text(toml, encoding="utf-8")

    template = tmp_path / "template.duckdb"
    con = duckdb.connect(str(template))
    try:
        con.execute("CREATE TABLE t (id BIGINT)")
    finally:
        con.close()

    log_path = tmp_path / "dmt.log"
    script = write_fake_dmt(tmp_path, log_path, template)
    monkeypatch.setenv("FACTPULL_DMT", str(script))

    rc = build_task.main(["build", "--workspace", str(w)])

    assert rc == 0
    assert log_path.exists()
    lines = log_path.read_text(encoding="utf-8").splitlines()
    assert lines == ["compile", "plan", "apply --allow-destructive", "test"]