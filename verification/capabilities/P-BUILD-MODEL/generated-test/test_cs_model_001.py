# hotdocs-criterion: sha256:29c4727fdcc4f9817c6a6fd3ad150e2198f0464730c37e8b6fd0d62cee1ba506
import os
import re
import stat
import sys

import duckdb

import build_task
import dmt_runner


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _write_fake_dmt(tmp_path):
    log_path = tmp_path / "dmt.log"
    script = tmp_path / "fake_dmt"
    source = (
        "#!" + sys.executable + "\n"
        "import sys\n"
        "log_path = " + repr(str(log_path)) + "\n"
        "arg = sys.argv[1] if len(sys.argv) > 1 else ''\n"
        "with open(log_path, 'a', encoding='utf-8') as fh:\n"
        "    fh.write(arg + '\\n')\n"
        "if arg == 'test':\n"
        "    print('PASS foreign_key__orders__customers')\n"
        "    print('Tests: 1 passed, 0 failed, 0 errored')\n"
        "sys.exit(0)\n"
    )
    script.write_text(source, encoding="utf-8")
    script.chmod(script.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return script, log_path


def _make_workspace(tmp_path):
    ws = tmp_path / "ws"
    (ws / "sources").mkdir(parents=True)
    db_path = tmp_path / "out.duckdb"
    toml = (
        "[model]\n"
        "provider = \"none\"\n"
        "\n"
        "[output]\n"
        "duckdb_path = '" + str(db_path) + "'\n"
    )
    (ws / "factpull.toml").write_text(toml, encoding="utf-8")
    (ws / "sources" / "customers.csv").write_text(
        "customer_id,name,email\n"
        "1,Alice Smith,alice@example.com\n"
        "2,Bob Jones,bob@example.com\n"
        "3,Carol White,carol@example.com\n",
        encoding="utf-8",
    )
    (ws / "sources" / "orders.csv").write_text(
        "order_id,customer_id,total\n"
        "101,1,19.50\n"
        "102,2,5.25\n"
        "103,1,42.00\n"
        "104,3,7.75\n",
        encoding="utf-8",
    )
    return ws, db_path


def _create_tables(db_path):
    # The fake dmt creates no table, so create the expected ones here.
    # Every column is VARCHAR and a possible surrogate key column is included
    # (nullable), so the load works whatever key the model chose.
    con = duckdb.connect(str(db_path))
    try:
        con.execute(
            'CREATE TABLE main."customers" ("customers_key" VARCHAR, "customer_id" VARCHAR, '
            '"name" VARCHAR, "email" VARCHAR)'
        )
        con.execute(
            'CREATE TABLE main."orders" ("orders_key" VARCHAR, "order_id" VARCHAR, '
            '"customer_id" VARCHAR, "total" VARCHAR)'
        )
    finally:
        con.close()


def _entity_blocks(text):
    blocks = {}
    matches = list(re.finditer(r"^- name: *(\S+)[ \t]*$", text, re.MULTILINE))
    for i, m in enumerate(matches):
        end = matches[i + 1].start() if i + 1 < len(matches) else len(text)
        name = m.group(1).strip("'\"")
        blocks[name] = text[m.start():end]
    return blocks


def test_cs_model_001_build_declares_customers_orders_with_fk(tmp_path, monkeypatch, capsys):
    ws, db_path = _make_workspace(tmp_path)
    fake_dmt, log_path = _write_fake_dmt(tmp_path)
    _create_tables(db_path)
    monkeypatch.setenv("FACTPULL_DMT", str(fake_dmt))
    repo_root = tmp_path / "repo"
    repo_root.mkdir()

    code = build_task.main(["build", "--workspace", str(ws)], repo_root=str(repo_root))
    out, err = capsys.readouterr()

    assert code == 0, "stdout:\n" + out + "\nstderr:\n" + err

    model_file = ws / "model" / "models" / "factpull.yml"
    assert model_file.is_file()
    text = model_file.read_text(encoding="utf-8")
    blocks = _entity_blocks(text)
    assert "customers" in blocks, text
    assert "orders" in blocks, text

    orders = blocks["orders"]
    assert "foreign_keys:" in orders, text
    fk_part = orders[orders.index("foreign_keys:"):]
    normalized = fk_part.replace("''", "'")
    assert "ref('customers')" in normalized, text
    fk_columns = re.search(r"columns:\s*\n((?:\s*- .*\n?)+)", fk_part)
    assert fk_columns is not None, text
    assert re.search(r"-\s*customer_id\b", fk_columns.group(1)), text

    # dmt test was run by the build, after compile, plan and apply
    calls = [line for line in log_path.read_text(encoding="utf-8").splitlines() if line]
    assert calls[:4] == ["compile", "plan", "apply", "test"], calls
    assert "Tests: 1 passed, 0 failed, 0 errored" in out
    assert "Build complete" in out

    # dmt test in model/ reports 0 failed tests
    result = dmt_runner.run_dmt(str(ws / "model"), ["test"], dmt_command=str(fake_dmt))
    tests = field(result, "tests")
    assert tests is not None
    assert field(tests, "failed") == 0
    assert field(result, "ok") is True
    assert os.path.isfile(str(db_path))