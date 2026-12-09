# hotdocs-criterion: sha256:883ea35694a068c3ca766c962d33a291b5bde0548a6f87cf8ef2fc5bc3dcca82
import json
import os
import stat
import sys

import duckdb

import build_task


def _write_fake_dmt(tmp_path, log_path):
    script = tmp_path / "fake_dmt.py"
    source = (
        "#!" + sys.executable + "\n"
        "import sys\n"
        "log_path = " + repr(str(log_path)) + "\n"
        "arg = sys.argv[1] if len(sys.argv) > 1 else ''\n"
        "with open(log_path, 'a', encoding='utf-8') as fh:\n"
        "    fh.write(arg + '\\n')\n"
        "if arg == 'test':\n"
        "    print('Tests: 1 passed, 0 failed, 0 errored')\n"
        "sys.exit(0)\n"
    )
    script.write_text(source, encoding="utf-8")
    mode = os.stat(script).st_mode
    os.chmod(script, mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return script


def _entity_blocks(text):
    blocks = {}
    current_name = None
    current_lines = []
    for line in text.splitlines():
        if line.startswith("- name: "):
            if current_name is not None:
                blocks[current_name] = current_lines
            current_name = line[len("- name: "):].strip().strip("'\"")
            current_lines = [line]
        elif current_name is not None:
            if line and not line.startswith(" ") and not line.startswith("-"):
                blocks[current_name] = current_lines
                current_name = None
                current_lines = []
            else:
                current_lines.append(line)
    if current_name is not None:
        blocks[current_name] = current_lines
    return blocks


def test_build_runs_all_steps_and_loads_tables(tmp_path, monkeypatch):
    w = tmp_path / "ws"
    sources = w / "sources"
    sources.mkdir(parents=True)
    (sources / "customers.csv").write_text("customer_id,name\n1,Ada\n2,Bob\n", encoding="utf-8")
    (sources / "orders.csv").write_text("order_id,customer_id\n10,1\n11,2\n", encoding="utf-8")
    (sources / "memo.md").write_text("# Memo\n\nSome notes.\n", encoding="utf-8")

    duckdb_path = tmp_path / "out.duckdb"
    toml = (
        "[model]\n"
        "provider = \"none\"\n"
        "\n"
        "[output]\n"
        "duckdb_path = " + repr(str(duckdb_path)) + "\n"
    )
    (w / "factpull.toml").write_text(toml, encoding="utf-8")

    log_path = tmp_path / "dmt.log"
    dmt = _write_fake_dmt(tmp_path, log_path)
    monkeypatch.setenv("FACTPULL_DMT", str(dmt))

    con = duckdb.connect(str(duckdb_path))
    try:
        con.execute("CREATE TABLE main.customers (customer_id INTEGER, name VARCHAR)")
        con.execute("CREATE TABLE main.orders (order_id INTEGER, customer_id INTEGER)")
    finally:
        con.close()

    repo_root = tmp_path / "repo"
    repo_root.mkdir()

    rc = build_task.main(["build", "--workspace", str(w)], repo_root=str(repo_root))
    assert rc == 0

    log_lines = [ln for ln in log_path.read_text(encoding="utf-8").splitlines() if ln != ""]
    assert log_lines == ["compile", "plan", "apply", "test"]

    model_file = w / "model" / "models" / "factpull.yml"
    assert model_file.is_file()
    text = model_file.read_text(encoding="utf-8")
    blocks = _entity_blocks(text)
    assert "customers" in blocks
    assert "orders" in blocks
    orders_text = "\n".join(blocks["orders"])
    assert "foreign_keys:" in orders_text
    ref_lines = [
        ln for ln in blocks["orders"]
        if "references:" in ln and "ref(" in ln and "customers" in ln
    ]
    assert ref_lines, orders_text

    con = duckdb.connect(str(duckdb_path), read_only=True)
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