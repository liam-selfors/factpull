# hotdocs-criterion: sha256:9768ca4d89c6f2ea69d21924d51087242c98a93420ee92ce565ccea85629ad2c
import json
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
    log_path = str(tmp_path / "dmt.log")
    template = str(tmp_path / "template.duckdb")
    script = tmp_path / "fake_dmt"
    source = (
        "#!" + sys.executable + "\n"
        "import os\n"
        "import shutil\n"
        "import sys\n"
        "LOG = " + repr(log_path) + "\n"
        "TEMPLATE = " + repr(template) + "\n"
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
        "                if len(v) >= 2 and v[0] == v[-1] and v[0] in ('\"', \"'\"):\n"
        "                    v = v[1:-1]\n"
        "                target = v\n"
        "    if target:\n"
        "        shutil.copyfile(TEMPLATE, target)\n"
        "if arg == 'test':\n"
        "    print('Tests: 1 passed, 0 failed, 0 errored')\n"
        "sys.exit(0)\n"
    )
    script.write_text(source, encoding="utf-8")
    script.chmod(script.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return str(script), log_path


def make_template(tmp_path):
    con = duckdb.connect(str(tmp_path / "template.duckdb"))
    try:
        con.execute(
            "CREATE TABLE main.customers (customer_id VARCHAR, city VARCHAR, customers_key VARCHAR)"
        )
        con.execute(
            "CREATE TABLE main.party (party_id VARCHAR, kind VARCHAR, name VARCHAR, "
            "email VARCHAR, members VARCHAR)"
        )
        con.execute(
            "CREATE TABLE main.party_member (member_kind VARCHAR, member_ref VARCHAR, "
            "party_id VARCHAR, source_id VARCHAR, name VARCHAR, email VARCHAR)"
        )
        con.execute("CHECKPOINT")
    finally:
        con.close()


def test_cs_model_002_query_counts_built_rows(tmp_path, monkeypatch, capsys):
    workspace = tmp_path / "ws"
    sources = workspace / "sources"
    sources.mkdir(parents=True)
    (sources / "customers.csv").write_text(
        "customer_id,city\n1,Oslo\n2,Rome\n3,Lima\n", encoding="utf-8"
    )
    duckdb_path = str(workspace / "factpull.duckdb")
    config = (
        "[model]\n"
        "provider = \"none\"\n"
        "\n"
        "[output]\n"
        "target = \"duckdb\"\n"
        "duckdb_path = " + json.dumps(duckdb_path) + "\n"
    )
    (workspace / "factpull.toml").write_text(config, encoding="utf-8")

    make_template(tmp_path)
    dmt_path, log_path = write_fake_dmt(tmp_path)
    monkeypatch.setenv("FACTPULL_DMT", dmt_path)
    monkeypatch.chdir(str(workspace))

    root = tool_root()
    code = build_task.main(["build", "--workspace", str(workspace)], repo_root=root)
    built = capsys.readouterr()
    assert code == 0, "build failed:\n" + built.out + "\n" + built.err
    assert os.path.exists(duckdb_path)

    code = query_task.main(["query", "select count(*) from customers"], repo_root=root)
    out = capsys.readouterr()
    assert code == 0, out.err
    lines = [line for line in out.out.splitlines() if line != ""]
    assert lines, out.out
    assert lines[-1] == "3", out.out