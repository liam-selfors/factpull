# hotdocs-criterion: sha256:6467d53edf12ee9248a98c33f699556a07577a494c63c325a16095a1892da20d
import os
import re
import stat

import duckdb

import build_task


def _write_fake_dmt(tmp_path):
    log_path = tmp_path / "dmt.log"
    script = tmp_path / "fake_dmt.sh"
    text = (
        "#!/bin/sh\n"
        + "echo \"$1\" >> " + "'" + str(log_path).replace("'", "'\\''") + "'" + "\n"
        + "if [ \"$1\" = \"test\" ]; then\n"
        + "  echo \"Tests: 1 passed, 0 failed, 0 errored\"\n"
        + "fi\n"
        + "exit 0\n"
    )
    script.write_text(text, encoding="utf-8")
    script.chmod(script.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return script, log_path


def _entity_blocks(text):
    blocks = {}
    current_name = None
    current_lines = []
    for line in text.splitlines():
        m = re.match(r"^- name: (.+)$", line)
        if m:
            if current_name is not None:
                blocks[current_name] = "\n".join(current_lines)
            current_name = m.group(1).strip().strip("'\"")
            current_lines = [line]
        elif current_name is not None:
            if line and not line.startswith(" ") and not line.startswith("-"):
                blocks[current_name] = "\n".join(current_lines)
                current_name = None
                current_lines = []
            else:
                current_lines.append(line)
    if current_name is not None:
        blocks[current_name] = "\n".join(current_lines)
    return blocks


def test_ac_build_010_tree_source_rows_and_provenance(tmp_path, monkeypatch, capsys):
    workspace = tmp_path / "ws"
    sources = workspace / "sources"
    sources.mkdir(parents=True)
    (sources / "orders.json").write_text(
        "{\"data\": [{\"id\": 7, \"customer\": \"Acme\", \"items\": [{\"sku\": \"A1\"}, {\"sku\": \"B2\"}]}]}",
        encoding="utf-8",
    )
    duckdb_path = tmp_path / "out.duckdb"
    (workspace / "factpull.toml").write_text(
        "[output]\n" + "duckdb_path = " + repr(str(duckdb_path)) + "\n",
        encoding="utf-8",
    )

    dmt_script, log_path = _write_fake_dmt(tmp_path)
    monkeypatch.setenv("FACTPULL_DMT", str(dmt_script))

    con = duckdb.connect(str(duckdb_path))
    try:
        con.execute("CREATE TABLE main.orders (id INTEGER, customer VARCHAR)")
        con.execute(
            "CREATE TABLE main.orders_items (orders_items_id INTEGER, orders_id INTEGER, sku VARCHAR)"
        )
    finally:
        con.close()

    rc = build_task.main(["build", "--workspace", str(workspace)])
    captured = capsys.readouterr()

    assert rc == 0, captured.err
    first_line = captured.out.splitlines()[0]
    assert first_line == "Read 2 table(s) from 1 source(s); skipped 0 source(s) of other kinds"

    model_file = workspace / "model" / "models" / "factpull.yml"
    assert model_file.is_file()
    model_text = model_file.read_text(encoding="utf-8")
    blocks = _entity_blocks(model_text)
    assert "orders" in blocks, model_text
    assert "orders_items" in blocks, model_text
    items_block = blocks["orders_items"]
    assert "foreign_keys:" in items_block, model_text
    assert ("ref('orders')" in items_block) or ("ref(''orders'')" in items_block), model_text

    con = duckdb.connect(str(duckdb_path))
    try:
        orders = con.execute("SELECT id, customer FROM main.orders").fetchall()
        assert sorted(orders) == [(7, "Acme")]

        items = con.execute(
            "SELECT orders_items_id, orders_id, sku FROM main.orders_items"
        ).fetchall()
        assert sorted(items) == [(1, 7, "A1"), (2, 7, "B2")]

        prov = con.execute(
            "SELECT entity, entity_key, field, source_id, location, quote, confidence "
            "FROM main.factpull_provenance "
            "WHERE entity = 'orders_items' AND entity_key = '2' AND field = 'sku'"
        ).fetchall()
    finally:
        con.close()

    assert (
        "orders_items",
        "2",
        "sku",
        "sources/orders.json",
        "pointer /data/0/items/1/sku",
        "B2",
        1.0,
    ) in prov, prov