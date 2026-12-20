# hotdocs-criterion: sha256:06493dccb7183970055d9b553cd44b2f1ed71e5acf0e5d5aff4782a1789f85f7
import json
import os
import stat
import sys

import duckdb

import build_task


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _write_fake_dmt(tmp_path):
    log_path = str(tmp_path / "dmt.log")
    script_path = tmp_path / "fake_dmt"
    source = (
        "#!" + sys.executable + "\n"
        "import sys\n"
        "with open(" + repr(log_path) + ", 'a', encoding='utf-8') as f:\n"
        "    f.write(sys.argv[1] + '\\n')\n"
        "if sys.argv[1] == " + repr("test") + ":\n"
        "    print(" + repr("Tests: 1 passed, 0 failed, 0 errored") + ")\n"
        "sys.exit(0)\n"
    )
    script_path.write_text(source, encoding="utf-8")
    mode = os.stat(script_path).st_mode
    os.chmod(script_path, mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return str(script_path), log_path


def test_build_runs_steps_and_saves_state(tmp_path, monkeypatch):
    w = tmp_path / "w"
    sources = w / "sources"
    sources.mkdir(parents=True)
    (sources / "customers.csv").write_bytes(b"customer_id,name\n1,Ada\n2,Bob\n")
    (sources / "orders.csv").write_bytes(b"order_id,customer_id\n10,1\n11,2\n")
    (sources / "memo.md").write_bytes(b"# Memo\n\nNothing to see here.\n")

    duckdb_path = tmp_path / "factpull.duckdb"
    toml_text = (
        "[output]\n"
        "duckdb_path = " + json.dumps(str(duckdb_path)) + "\n"
    )
    (w / "factpull.toml").write_text(toml_text, encoding="utf-8")

    con = duckdb.connect(str(duckdb_path))
    try:
        con.execute('CREATE TABLE main.customers (customer_id INTEGER, name VARCHAR)')
        con.execute('CREATE TABLE main.orders (order_id INTEGER, customer_id INTEGER)')
    finally:
        con.close()

    dmt_path, log_path = _write_fake_dmt(tmp_path)
    monkeypatch.setenv("FACTPULL_DMT", dmt_path)

    rc = build_task.main(["build", "--workspace", str(w)])
    assert rc == 0

    with open(log_path, encoding="utf-8") as f:
        logged = [line for line in f.read().splitlines() if line != ""]
    assert logged == ["compile", "plan", "apply", "test"]

    model_file = w / "model" / "models" / "factpull.yml"
    assert model_file.is_file()
    text = model_file.read_text(encoding="utf-8")
    assert "name: customers\n" in text
    assert "name: orders\n" in text
    customers_at = text.index("name: customers\n")
    orders_at = text.index("name: orders\n")
    assert customers_at < orders_at
    ref_forms = ["ref('customers')", "ref(''customers'')", 'ref(\'customers\')']
    ref_positions = [text.find(form, orders_at) for form in ref_forms]
    ref_positions = [p for p in ref_positions if p != -1]
    assert ref_positions, "no foreign key on orders referencing ref('customers')"
    assert "foreign_keys:" in text[orders_at:]

    con = duckdb.connect(str(duckdb_path), read_only=True)
    try:
        n_customers = con.execute('SELECT count(*) FROM main.customers').fetchone()[0]
        n_orders = con.execute('SELECT count(*) FROM main.orders').fetchone()[0]
    finally:
        con.close()
    assert n_customers == 2
    assert n_orders == 2

    state_path = w / ".factpull" / "state.json"
    assert state_path.is_file()
    state = json.loads(state_path.read_text(encoding="utf-8"))
    assert isinstance(state, dict)
    assert "sources/customers.csv" in state
    assert "sources/memo.md" in state
    assert "sources/orders.csv" in state