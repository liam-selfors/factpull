# hotdocs-criterion: sha256:6afd359785fde962e0f35be3ef34148e1cfd8d21f7e8f4856f57820841531ffb
import json
import os
import stat
import sys

import duckdb

import build_task


def _write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="") as handle:
        handle.write(text)


def _make_fake_dmt(tmp_path, log_path):
    script_path = str(tmp_path / "fake_dmt")
    source = (
        "#!" + sys.executable + "\n"
        "import sys\n"
        "arg = sys.argv[1] if len(sys.argv) > 1 else ''\n"
        "with open(" + repr(log_path) + ", 'a', encoding='utf-8') as handle:\n"
        "    handle.write(arg + '\\n')\n"
        "if arg == 'test':\n"
        "    print(" + repr("Tests: 1 passed, 0 failed, 0 errored") + ")\n"
        "sys.exit(0)\n"
    )
    _write(script_path, source)
    mode = os.stat(script_path).st_mode
    os.chmod(script_path, mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return script_path


def _entity_blocks(text):
    blocks = {}
    current = None
    for line in text.splitlines():
        if line.startswith("- name:"):
            current = line[len("- name:"):].strip().strip("'\"")
            blocks[current] = []
            continue
        if current is not None:
            if line and not line.startswith(" ") and not line.startswith("-"):
                current = None
                continue
            blocks[current].append(line)
    return {name: "\n".join(lines) for name, lines in blocks.items()}


def test_build_runs_all_steps_and_saves_state(tmp_path, monkeypatch):
    workspace = tmp_path / "ws"
    workspace.mkdir()
    duckdb_path = str(tmp_path / "out.duckdb")

    _write(
        str(workspace / "factpull.toml"),
        "[model]\n"
        "provider = \"none\"\n"
        "\n"
        "[output]\n"
        "duckdb_path = " + json.dumps(duckdb_path) + "\n",
    )
    _write(str(workspace / "sources" / "customers.csv"), "customer_id,name\n1,Ada\n2,Bob\n")
    _write(str(workspace / "sources" / "orders.csv"), "order_id,customer_id\n10,1\n11,2\n")
    _write(str(workspace / "sources" / "memo.md"), "# Memo\n\nSome notes.\n")

    log_path = str(tmp_path / "dmt.log")
    dmt_path = _make_fake_dmt(tmp_path, log_path)
    monkeypatch.setenv("FACTPULL_DMT", dmt_path)

    con = duckdb.connect(duckdb_path)
    try:
        con.execute("CREATE TABLE main.customers (customer_id INTEGER, name VARCHAR)")
        con.execute("CREATE TABLE main.orders (order_id INTEGER, customer_id INTEGER)")
    finally:
        con.close()

    w = str(workspace)
    result = build_task.main(["build", "--workspace", w])

    assert result == 0

    with open(log_path, encoding="utf-8") as handle:
        logged = [line for line in handle.read().splitlines() if line != ""]
    assert logged == ["compile", "plan", "apply", "test"]

    model_file = workspace / "model" / "models" / "factpull.yml"
    assert model_file.is_file()
    text = model_file.read_text(encoding="utf-8")
    blocks = _entity_blocks(text)
    assert "customers" in blocks
    assert "orders" in blocks
    orders_block = blocks["orders"]
    assert "foreign_keys:" in orders_block
    assert ("ref('customers')" in orders_block) or ("ref(''customers'')" in orders_block)

    con = duckdb.connect(duckdb_path, read_only=True)
    try:
        customers_count = con.execute("SELECT COUNT(*) FROM main.customers").fetchone()[0]
        orders_count = con.execute("SELECT COUNT(*) FROM main.orders").fetchone()[0]
    finally:
        con.close()
    assert customers_count == 2
    assert orders_count == 2

    state_path = workspace / ".factpull" / "state.json"
    assert state_path.is_file()
    state = json.loads(state_path.read_text(encoding="utf-8"))
    assert isinstance(state, dict)
    assert set(state.keys()) == {
        "sources/customers.csv",
        "sources/memo.md",
        "sources/orders.csv",
    }