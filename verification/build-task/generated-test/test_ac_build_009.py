# hotdocs-criterion: sha256:635af6482f181a0dd5af5d0712001e97caef3f94a26096d6ead9a9c87f296555
import os
import stat
import sys

import duckdb

import build_task


def make_duckdb_with_t(path):
    con = duckdb.connect(str(path))
    try:
        con.execute("CREATE TABLE t (id BIGINT)")
    finally:
        con.close()


def write_fake_dmt(script_path, log_path, template_path):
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
        "                    target = s[len('path:'):].strip().strip(" + repr("'\"") + ")\n"
        "    if target:\n"
        "        shutil.copyfile(TEMPLATE, target)\n"
        "if args and args[0] == 'test':\n"
        "    print('Tests: 1 passed, 0 failed, 0 errored')\n"
        "sys.exit(0)\n"
    )
    script_path.write_text(source, encoding="utf-8")
    mode = os.stat(script_path).st_mode
    os.chmod(script_path, mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)


def test_ac_build_009_build_runs_dmt_commands_in_order(tmp_path, monkeypatch):
    w = tmp_path / "w"
    w.mkdir()
    (w / "factpull.toml").write_text(
        "[output]\n" + "duckdb_path = " + repr("factpull.duckdb") + "\n",
        encoding="utf-8",
    )
    sources = w / "sources"
    sources.mkdir()
    (sources / "t.csv").write_text("id\n1\n", encoding="utf-8")

    # The DuckDB file already has table t, from a previous build whose
    # project describes it, so it is one of Factpull's own objects.
    make_duckdb_with_t(w / "factpull.duckdb")
    models = w / "model" / "models"
    models.mkdir(parents=True)
    (models / "factpull.yml").write_text(
        "version: 1\n"
        "entities:\n"
        "- name: t\n"
        "  schema: main\n"
        "  description: ''\n"
        "  columns:\n"
        "  - name: id\n"
        "    type: bigint\n"
        "    nullable: false\n"
        "    description: ''\n"
        "  primary_key:\n"
        "  - id\n",
        encoding="utf-8",
    )

    # Template that the fake dmt copies on apply, as a real apply would
    # create the tables in the next database.
    template = tmp_path / "template.duckdb"
    make_duckdb_with_t(template)

    log_path = tmp_path / "dmt.log"
    dmt = tmp_path / "fake_dmt.py"
    write_fake_dmt(dmt, log_path, template)
    monkeypatch.setenv("FACTPULL_DMT", str(dmt))

    rc = build_task.main(["build", "--workspace", str(w)])

    assert rc == 0
    lines = log_path.read_text(encoding="utf-8").splitlines()
    assert lines == ["compile", "plan", "apply --allow-destructive", "test"]