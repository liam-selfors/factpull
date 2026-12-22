# hotdocs-criterion: sha256:d177ecd58405b73f135badec64d3825b483af887a350a42270bf47601b6d3b3e
"""CS-MODEL-002: after "factpull build" from a 3-row customers.csv,
"factpull query 'select count(*) from customers'" prints 3."""

import os
import stat
import sys
from pathlib import Path

import duckdb

import build_task
import query_task


def tool_root():
    gen = next(p for p in Path(build_task.__file__).resolve().parents if p.name == "gen")
    return str(gen.parent)


def write_fake_dmt(tmp_path):
    log = tmp_path / "dmt.log"
    script = tmp_path / "fake_dmt"
    source = (
        "#!" + sys.executable + "\n"
        "import sys\n"
        "arg = sys.argv[1] if len(sys.argv) > 1 else ''\n"
        "with open(" + repr(str(log)) + ", 'a', encoding='utf-8') as f:\n"
        "    f.write(arg + '\\n')\n"
        "if arg == 'test':\n"
        "    print('Tests: 1 passed, 0 failed, 0 errored')\n"
        "sys.exit(0)\n"
    )
    script.write_text(source, encoding="utf-8")
    script.chmod(script.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return script, log


def test_cs_model_002_query_counts_built_rows(tmp_path, monkeypatch, capsys):
    root = tool_root()

    workspace = tmp_path / "ws"
    sources = workspace / "sources"
    sources.mkdir(parents=True)
    (sources / "customers.csv").write_text(
        "customer_id,name,email\n"
        "1,Ann,ann@example.com\n"
        "2,Bob,bob@example.com\n"
        "3,Cy,cy@example.com\n",
        encoding="utf-8",
    )

    db_path = tmp_path / "factpull.duckdb"
    toml = (
        "[model]\n"
        "provider = \"none\"\n"
        "\n"
        "[output]\n"
        "target = \"duckdb\"\n"
        "duckdb_path = " + repr(str(db_path)).replace("'", "\"") + "\n"
    )
    (workspace / "factpull.toml").write_text(toml, encoding="utf-8")

    script, log = write_fake_dmt(tmp_path)
    monkeypatch.setenv("FACTPULL_DMT", str(script))
    monkeypatch.chdir(workspace)

    # A fake dmt creates no table, so the test creates the expected table
    # itself. Extra nullable columns cover a surrogate key, if one is added.
    con = duckdb.connect(str(db_path))
    try:
        con.execute(
            'CREATE TABLE main."customers" ('
            '"customers_key" VARCHAR, "customer_id" VARCHAR, '
            '"name" VARCHAR, "email" VARCHAR)'
        )
    finally:
        con.close()

    code = build_task.main(["build", "--workspace", str(workspace)], repo_root=root)
    built = capsys.readouterr()
    assert code == 0, "build failed: stdout=" + built.out + " stderr=" + built.err
    assert log.is_file()
    assert "test" in log.read_text(encoding="utf-8").split("\n")

    code = query_task.main(
        ["query", "select count(*) from customers", "--workspace", str(workspace)],
        repo_root=root,
    )
    out = capsys.readouterr()
    assert code == 0, "query failed: stderr=" + out.err
    lines = out.out.splitlines()
    assert lines, "query printed nothing"
    assert lines[-1] == "3"
    assert len(lines) == 2