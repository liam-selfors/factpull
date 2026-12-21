# hotdocs-criterion: sha256:ec49acbcdd1d2491e3e87b0143a0bacc025449128bbb4c1609f67f39948e6770
"""CS-MODEL-002: after "factpull build" from customers.csv holding 3 rows,
"factpull query 'select count(*) from customers'" prints 3."""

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
        "                v = s[len('path:'):].strip()\n"
        "                if len(v) >= 2 and v[0] == v[-1] and v[0] in ('\\'', '\"'):\n"
        "                    v = v[1:-1]\n"
        "                target = v\n"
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


def test_cs_model_002_query_counts_built_rows(tmp_path, monkeypatch, capsys):
    tool_root = _tool_root()

    workspace = tmp_path / "ws"
    sources = workspace / "sources"
    sources.mkdir(parents=True)
    db_path = tmp_path / "factpull.duckdb"

    toml = (
        "[sources]\n"
        "paths = [\"sources\"]\n"
        "\n"
        "[model]\n"
        "provider = \"none\"\n"
        "\n"
        "[output]\n"
        "target = \"duckdb\"\n"
        "duckdb_path = " + '"' + str(db_path).replace("\\", "\\\\") + '"' + "\n"
    )
    (workspace / "factpull.toml").write_text(toml, encoding="utf-8")
    (sources / "customers.csv").write_text(
        "customer_id,name,email\n"
        "1,Ada Lovelace,ada@example.com\n"
        "2,Grace Hopper,grace@example.com\n"
        "3,Alan Turing,alan@example.com\n",
        encoding="utf-8",
    )

    # Template database standing in for the tables a real "dmt apply" creates.
    template = tmp_path / "template.duckdb"
    con = duckdb.connect(str(template))
    try:
        con.execute(
            "CREATE TABLE main.customers ("
            "customers_key VARCHAR, customer_id VARCHAR, name VARCHAR, email VARCHAR)"
        )
    finally:
        con.close()

    log_path = tmp_path / "dmt.log"
    fake = _write_fake_dmt(tmp_path, log_path, template)
    monkeypatch.setenv("FACTPULL_DMT", str(fake))
    monkeypatch.chdir(workspace)

    rc = build_task.main(["build", "--workspace", str(workspace)], repo_root=tool_root)
    build_out = capsys.readouterr()
    assert rc == 0, "build failed: stdout=" + build_out.out + " stderr=" + build_out.err
    assert db_path.exists()
    assert "apply" in log_path.read_text(encoding="utf-8").splitlines()

    rc = query_task.main(
        ["query", "select count(*) from customers", "--workspace", str(workspace)],
        repo_root=tool_root,
    )
    out = capsys.readouterr()
    assert rc == 0, "query failed: stderr=" + out.err
    lines = [line for line in out.out.split("\n") if line != ""]
    assert lines, "query printed nothing"
    assert lines[-1] == "3"