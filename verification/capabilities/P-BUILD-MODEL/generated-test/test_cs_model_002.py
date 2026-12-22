# hotdocs-criterion: sha256:cdc3d551b912ce5b32b1e756ad544e5f51171dd757c67e71a019919f8d72c8e6
import os
import stat
import sys
from pathlib import Path

import duckdb

import build_task
import query_task


def _tool_root():
    gen = next(p for p in Path(build_task.__file__).resolve().parents if p.name == "gen")
    return str(gen.parent)


def _write_fake_dmt(tmp_path, log_path, template_path):
    script = (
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
        "                target = s[len('path:'):].strip().strip(" + repr("'\"") + ")\n"
        "    if target:\n"
        "        shutil.copyfile(TEMPLATE, target)\n"
        "if arg == 'test':\n"
        "    print('Tests: 1 passed, 0 failed, 0 errored')\n"
        "sys.exit(0)\n"
    )
    path = tmp_path / "dmt"
    path.write_text(script, encoding="utf-8")
    path.chmod(path.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return path


def test_cs_model_002_query_counts_built_rows(tmp_path, monkeypatch, capsys):
    tool_root = _tool_root()

    workspace = tmp_path / "ws"
    sources = workspace / "sources"
    sources.mkdir(parents=True)
    duckdb_path = tmp_path / "factpull.duckdb"
    (workspace / "factpull.toml").write_text(
        "[model]\n"
        "provider = \"none\"\n"
        "\n"
        "[output]\n"
        "target = \"duckdb\"\n"
        "duckdb_path = " + repr(str(duckdb_path)).replace("'", "\"") + "\n",
        encoding="utf-8",
    )
    (sources / "customers.csv").write_text(
        "customer_id,city\n1,Oslo\n2,Rome\n3,Lima\n", encoding="utf-8"
    )

    # Template database: the fake dmt's apply copies it to the next database,
    # the way a real dmt apply creates the modelled table.
    template = tmp_path / "template.duckdb"
    con = duckdb.connect(str(template))
    try:
        con.execute(
            "CREATE TABLE main.customers ("
            "customers_key VARCHAR, customer_id VARCHAR, city VARCHAR)"
        )
    finally:
        con.close()

    log_path = tmp_path / "dmt.log"
    fake = _write_fake_dmt(tmp_path, log_path, template)
    monkeypatch.setenv("FACTPULL_DMT", str(fake))
    monkeypatch.chdir(workspace)

    code = build_task.main(["build"], repo_root=tool_root)
    built = capsys.readouterr()
    assert code == 0, built.out + "\n" + built.err
    assert duckdb_path.exists()
    assert "apply" in log_path.read_text(encoding="utf-8").split()

    code = query_task.main(["query", "select count(*) from customers"], repo_root=tool_root)
    out = capsys.readouterr()
    assert code == 0, out.err
    lines = out.out.splitlines()
    assert len(lines) == 2, out.out
    assert lines[-1] == "3"