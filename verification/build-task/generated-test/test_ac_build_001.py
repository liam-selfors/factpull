# hotdocs-criterion: sha256:ca1b99086ac8f6e76a247a8c519dbfc960462505128709bfeeee488344a8e170
import json
import os
import re
import stat
import sys

import build_task


def _write_fake_dmt(tmp_path, log_path):
    script = tmp_path / "fake_dmt"
    src = (
        "#!" + sys.executable + "\n"
        "import sys\n"
        "arg = sys.argv[1] if len(sys.argv) > 1 else ''\n"
        "with open(" + repr(str(log_path)) + ", 'a', encoding='utf-8') as fh:\n"
        "    fh.write(arg + '\\n')\n"
        "if arg == 'test':\n"
        "    print('Tests: 1 passed, 0 failed, 0 errored')\n"
        "sys.exit(0)\n"
    )
    script.write_text(src, encoding="utf-8")
    script.chmod(script.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return script


def test_build_runs_all_steps_and_saves_state(tmp_path, monkeypatch):
    import duckdb

    w = tmp_path / "ws"
    sources = w / "sources"
    sources.mkdir(parents=True)
    (sources / "customers.csv").write_text("customer_id,name\n1,Ada\n2,Bob\n", encoding="utf-8")
    (sources / "orders.csv").write_text("order_id,customer_id\n10,1\n11,2\n", encoding="utf-8")
    (sources / "memo.md").write_text("# Memo\n\nSome notes.\n", encoding="utf-8")

    duckdb_path = tmp_path / "fp.duckdb"
    toml = "[output]\n" + "duckdb_path = " + repr(str(duckdb_path)) + "\n"
    (w / "factpull.toml").write_text(toml, encoding="utf-8")

    log_path = tmp_path / "dmt.log"
    script = _write_fake_dmt(tmp_path, log_path)
    monkeypatch.setenv("FACTPULL_DMT", str(script))

    con = duckdb.connect(str(duckdb_path))
    try:
        con.execute("CREATE TABLE main.customers (customer_id INTEGER, name VARCHAR)")
        con.execute("CREATE TABLE main.orders (order_id INTEGER, customer_id INTEGER)")
    finally:
        con.close()

    rc = build_task.main(["build", "--workspace", str(w)])
    assert rc == 0

    # dmt log
    assert log_path.is_file()
    lines = [ln for ln in log_path.read_text(encoding="utf-8").splitlines() if ln != ""]
    assert lines == ["compile", "plan", "apply", "test"]

    # model file
    model_file = w / "model" / "models" / "factpull.yml"
    assert model_file.is_file()
    text = model_file.read_text(encoding="utf-8")
    cust = re.search(r"^\s*-?\s*name: customers\s*$", text, re.MULTILINE)
    orders = re.search(r"^\s*-?\s*name: orders\s*$", text, re.MULTILINE)
    assert cust is not None, text
    assert orders is not None, text
    ref_match = re.search(
        r"references:\s*(ref\('customers'\)|'ref\(''customers''\)'|\"ref\('customers'\)\")",
        text,
    )
    assert ref_match is not None, text
    # the foreign key belongs to the orders entity
    assert "foreign_keys:" in text
    if orders.start() > cust.start():
        assert ref_match.start() > orders.start()
    else:
        assert orders.start() < ref_match.start() < cust.start()

    # loaded rows
    con = duckdb.connect(str(duckdb_path))
    try:
        assert con.execute("SELECT count(*) FROM main.customers").fetchone()[0] == 2
        assert con.execute("SELECT count(*) FROM main.orders").fetchone()[0] == 2
    finally:
        con.close()

    # state file
    state_path = w / ".factpull" / "state.json"
    assert state_path.is_file()
    state = json.loads(state_path.read_text(encoding="utf-8"))
    for key in ("sources/customers.csv", "sources/memo.md", "sources/orders.csv"):
        assert key in state