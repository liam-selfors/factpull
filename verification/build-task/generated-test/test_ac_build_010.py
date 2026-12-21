# hotdocs-criterion: sha256:9f32acc0c9c41b3d179528a389bc1f2c924c30ec2bf003b1afcdac349d32a41e
import os
import re
import stat
import sys

import duckdb

import build_task


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _write_fake_dmt(tmp_path):
    log_path = tmp_path / "dmt.log"
    script = tmp_path / "fake_dmt.py"
    source = (
        "#!" + sys.executable + "\n"
        "import sys\n"
        "LOG = " + repr(str(log_path)) + "\n"
        "arg = sys.argv[1] if len(sys.argv) > 1 else ''\n"
        "with open(LOG, 'a', encoding='utf-8') as fh:\n"
        "    fh.write(arg + '\\n')\n"
        "if arg == 'test':\n"
        "    print(" + repr("Tests: 1 passed, 0 failed, 0 errored") + ")\n"
        "sys.exit(0)\n"
    )
    script.write_text(source, encoding="utf-8")
    script.chmod(script.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return script, log_path


def _entity_chunks(text):
    lines = text.splitlines()
    pattern = re.compile(r"^(\s*)- name: (.+?)\s*$")
    matches = []
    for i, line in enumerate(lines):
        m = pattern.match(line)
        if m:
            matches.append((i, len(m.group(1)), m.group(2).strip().strip("'\"")))
    assert matches, "no entity entries found in factpull.yml"
    min_indent = min(m[1] for m in matches)
    starts = [(i, name) for i, indent, name in matches if indent == min_indent]
    chunks = {}
    for k, (i, name) in enumerate(starts):
        end = starts[k + 1][0] if k + 1 < len(starts) else len(lines)
        chunks[name] = "\n".join(lines[i:end])
    return chunks


def test_ac_build_010_tree_source_rows_and_provenance(tmp_path, monkeypatch, capsys):
    workspace = tmp_path / "ws"
    sources = workspace / "sources"
    sources.mkdir(parents=True)
    (sources / "orders.json").write_text(
        "{\"data\": [{\"id\": 7, \"customer\": \"Acme\", \"items\": [{\"sku\": \"A1\"}, {\"sku\": \"B2\"}]}]}",
        encoding="utf-8",
    )
    db_path = tmp_path / "out.duckdb"
    (workspace / "factpull.toml").write_text(
        "[output]\n" + "duckdb_path = " + repr(str(db_path)).replace("'", "\"") + "\n"
        if "\"" not in str(db_path) and "\\" not in str(db_path)
        else "[output]\n" + "duckdb_path = '" + str(db_path) + "'\n",
        encoding="utf-8",
    )

    con = duckdb.connect(str(db_path))
    try:
        con.execute("CREATE TABLE main.orders (id INTEGER, customer VARCHAR)")
        con.execute(
            "CREATE TABLE main.orders_items (orders_items_id INTEGER, orders_id INTEGER, sku VARCHAR)"
        )
    finally:
        con.close()

    script, log_path = _write_fake_dmt(tmp_path)
    monkeypatch.setenv("FACTPULL_DMT", str(script))

    rc = build_task.main(["build", "--workspace", str(workspace)])
    captured = capsys.readouterr()

    assert rc == 0, captured.err
    out_lines = captured.out.splitlines()
    assert out_lines, "no stdout"
    assert out_lines[0] == "Read 2 table(s) from 1 source(s); skipped 0 source(s) of other kinds"

    # the fake dmt ran
    assert log_path.exists()
    assert "test" in log_path.read_text(encoding="utf-8").split()

    model_file = workspace / "model" / "models" / "factpull.yml"
    assert model_file.is_file()
    text = model_file.read_text(encoding="utf-8")
    chunks = _entity_chunks(text)
    assert "orders" in chunks
    assert "orders_items" in chunks
    items_chunk = chunks["orders_items"]
    assert "foreign_keys:" in items_chunk
    assert ("ref('orders')" in items_chunk) or ("ref(''orders'')" in items_chunk)

    con = duckdb.connect(str(db_path), read_only=True)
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
    ) in prov