# hotdocs-criterion: sha256:3fb2e5f410ce42ca5009a709e08539b7555930ba375aaaa96c4b19bddea7523a
import json
import os
import stat
import sys

import duckdb

import build_task


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _make_fake_dmt(tmp_path):
    log_path = tmp_path / "dmt.log"
    script = tmp_path / "fake_dmt"
    source = (
        "#!" + sys.executable + "\n"
        "import sys\n"
        "with open(" + repr(str(log_path)) + ", 'a', encoding='utf-8') as f:\n"
        "    f.write((sys.argv[1] if len(sys.argv) > 1 else '') + '\\n')\n"
        "if len(sys.argv) > 1 and sys.argv[1] == 'test':\n"
        "    print(" + repr("Tests: 1 passed, 0 failed, 0 errored") + ")\n"
        "sys.exit(0)\n"
    )
    script.write_text(source, encoding="utf-8")
    script.chmod(script.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return script, log_path


def _entity_blocks(yml_text):
    blocks = {}
    current_name = None
    current_lines = []
    for line in yml_text.splitlines():
        if line.startswith("- "):
            if current_name is not None:
                blocks[current_name] = current_lines
            current_lines = [line]
            first = line[2:].strip()
            if first.startswith("name:"):
                current_name = first[len("name:"):].strip().strip("'\"")
            else:
                current_name = None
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


def test_ac_build_010_tree_source_rows_and_provenance(tmp_path, monkeypatch, capsys):
    workspace = tmp_path / "ws"
    sources = workspace / "sources"
    sources.mkdir(parents=True)
    duckdb_path = tmp_path / "out.duckdb"

    toml_text = "[output]\n" + "duckdb_path = " + json.dumps(str(duckdb_path)) + "\n"
    (workspace / "factpull.toml").write_text(toml_text, encoding="utf-8")

    orders_text = (
        "{\"data\": [{\"id\": 7, \"customer\": \"Acme\", "
        "\"items\": [{\"sku\": \"A1\"}, {\"sku\": \"B2\"}]}]}"
    )
    (sources / "orders.json").write_text(orders_text, encoding="utf-8")

    script, log_path = _make_fake_dmt(tmp_path)
    monkeypatch.setenv("FACTPULL_DMT", str(script))

    con = duckdb.connect(str(duckdb_path))
    try:
        con.execute("CREATE TABLE main.orders (id INTEGER, customer VARCHAR)")
        con.execute(
            "CREATE TABLE main.orders_items "
            "(orders_items_id INTEGER, orders_id INTEGER, sku VARCHAR)"
        )
    finally:
        con.close()

    rc = build_task.main(["build", "--workspace", str(workspace)])
    captured = capsys.readouterr()

    assert rc == 0, captured.err
    lines = captured.out.splitlines()
    assert lines, captured.out
    assert lines[0] == "Read 2 table(s) from 1 source(s); skipped 0 source(s) of other kinds"

    yml_path = workspace / "model" / "models" / "factpull.yml"
    assert yml_path.is_file()
    yml_text = yml_path.read_text(encoding="utf-8")
    blocks = _entity_blocks(yml_text)
    assert "orders" in blocks, yml_text
    assert "orders_items" in blocks, yml_text

    items_block = "\n".join(blocks["orders_items"])
    assert "foreign_keys:" in items_block, yml_text
    assert (
        "ref('orders')" in items_block or "'ref(''orders'')'" in items_block
        or "\"ref('orders')\"" in items_block
    ), yml_text

    con = duckdb.connect(str(duckdb_path))
    try:
        orders_rows = con.execute(
            "SELECT id, customer FROM main.orders ORDER BY id"
        ).fetchall()
        items_rows = con.execute(
            "SELECT orders_items_id, orders_id, sku FROM main.orders_items "
            "ORDER BY orders_items_id"
        ).fetchall()
        prov_rows = con.execute(
            "SELECT entity, entity_key, field, source_id, location, quote, confidence "
            "FROM main.factpull_provenance"
        ).fetchall()
    finally:
        con.close()

    assert orders_rows == [(7, "Acme")]
    assert items_rows == [(1, 7, "A1"), (2, 7, "B2")]

    expected = (
        "orders_items",
        "2",
        "sku",
        "sources/orders.json",
        "pointer /data/0/items/1/sku",
        "B2",
    )
    matching = [r for r in prov_rows if tuple(r[:6]) == expected]
    assert matching, prov_rows
    assert any(float(r[6]) == 1.0 for r in matching), matching