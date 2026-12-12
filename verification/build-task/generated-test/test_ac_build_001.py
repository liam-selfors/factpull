# hotdocs-criterion: sha256:736c0c87318a7f9dd121f64a522c1016279c30862dcfad0f4fd8686ab088e14f
import json
import os
import stat
import sys

import duckdb

import build_task


def _write_fake_dmt(tmp_path, log_path):
    script = tmp_path / "fake_dmt.py"
    text = (
        "#!" + sys.executable + "\n"
        "import sys\n"
        "log_path = " + repr(str(log_path)) + "\n"
        "arg = sys.argv[1] if len(sys.argv) > 1 else ''\n"
        "with open(log_path, 'a', encoding='utf-8') as f:\n"
        "    f.write(arg + '\\n')\n"
        "if arg == 'test':\n"
        "    print('Tests: 1 passed, 0 failed, 0 errored')\n"
        "sys.exit(0)\n"
    )
    script.write_text(text, encoding="utf-8")
    script.chmod(script.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return script


def _make_workspace(tmp_path):
    w = tmp_path / "ws"
    sources = w / "sources"
    sources.mkdir(parents=True)
    (sources / "customers.csv").write_text("customer_id,name\n1,Ada\n2,Bob\n", encoding="utf-8")
    (sources / "orders.csv").write_text("order_id,customer_id\n10,1\n11,2\n", encoding="utf-8")
    (sources / "memo.md").write_text("# Memo\n\nSome notes.\n", encoding="utf-8")
    duckdb_path = tmp_path / "factpull.duckdb"
    toml = (
        "[model]\n"
        "provider = " + json.dumps("none") + "\n"
        "\n"
        "[output]\n"
        "duckdb_path = " + json.dumps(str(duckdb_path)) + "\n"
    )
    (w / "factpull.toml").write_text(toml, encoding="utf-8")
    return w, duckdb_path


def _entity_line_index(lines, name):
    for i, line in enumerate(lines):
        if line.strip() == "- name: " + name:
            return i
    return -1


def _is_fk_reference(line):
    s = line.strip()
    return s in (
        "references: ref('customers')",
        "references: \"ref('customers')\"",
        "references: 'ref(''customers'')'",
    )


def test_build_runs_all_steps_and_saves_state(tmp_path, monkeypatch):
    w, duckdb_path = _make_workspace(tmp_path)
    log_path = tmp_path / "dmt.log"
    fake = _write_fake_dmt(tmp_path, log_path)
    monkeypatch.setenv("FACTPULL_DMT", str(fake))

    con = duckdb.connect(str(duckdb_path))
    try:
        con.execute("CREATE TABLE main.customers (customer_id INTEGER, name VARCHAR)")
        con.execute("CREATE TABLE main.orders (order_id INTEGER, customer_id INTEGER)")
    finally:
        con.close()

    rc = build_task.main(["build", "--workspace", str(w)])
    assert rc == 0

    log_lines = log_path.read_text(encoding="utf-8").splitlines()
    assert log_lines == ["compile", "plan", "apply", "test"]

    model_file = w / "model" / "models" / "factpull.yml"
    assert model_file.is_file()
    lines = model_file.read_text(encoding="utf-8").splitlines()
    ci = _entity_line_index(lines, "customers")
    oi = _entity_line_index(lines, "orders")
    assert ci >= 0, "entity customers not declared"
    assert oi >= 0, "entity orders not declared"
    assert ci < oi
    assert not any(_is_fk_reference(l) for l in lines[ci:oi]), "customers should have no fk to itself"
    assert any(_is_fk_reference(l) for l in lines[oi:]), "orders has no foreign key referencing ref('customers')"
    assert any(l.strip() == "foreign_keys:" for l in lines[oi:])

    con = duckdb.connect(str(duckdb_path))
    try:
        assert con.execute("SELECT count(*) FROM main.customers").fetchone()[0] == 2
        assert con.execute("SELECT count(*) FROM main.orders").fetchone()[0] == 2
    finally:
        con.close()

    state_path = w / ".factpull" / "state.json"
    assert state_path.is_file()
    state = json.loads(state_path.read_text(encoding="utf-8"))
    assert set(state.keys()) == {
        "sources/customers.csv",
        "sources/memo.md",
        "sources/orders.csv",
    }