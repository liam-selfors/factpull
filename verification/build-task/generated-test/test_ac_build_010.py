# hotdocs-criterion: sha256:318e26522efca7491ec4fd68793a6cadb596f742b76410982e56168f1a05532c
import json
import os
import re
import stat
import sys
from pathlib import Path

import duckdb

import build_task


ORDERS_JSON = "{\"data\": [{\"id\": 7, \"customer\": \"Acme\", \"items\": [{\"sku\": \"A1\"}, {\"sku\": \"B2\"}]}]}"


def _tool_root():
    gen = next(p for p in Path(build_task.__file__).resolve().parents if p.name == "gen")
    return str(gen.parent)


def _make_fake_dmt(tmp_path):
    log_path = tmp_path / "dmt.log"
    script = tmp_path / "fake_dmt"
    source = (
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
    script.write_text(source, encoding="utf-8")
    script.chmod(script.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return script, log_path


def _entity_blocks(text):
    lines = text.splitlines()
    start = None
    for i, line in enumerate(lines):
        if line.strip() == "entities:":
            start = i + 1
            break
    assert start is not None, text
    indent = None
    for line in lines[start:]:
        m = re.match(r"^(\s*)- name: ", line)
        if m:
            indent = m.group(1)
            break
    assert indent is not None, text
    pattern = re.compile("^" + re.escape(indent) + r"- name: (.*)$")
    blocks = {}
    current = None
    for line in lines[start:]:
        m = pattern.match(line)
        if m:
            current = m.group(1).strip().strip("'\"")
            blocks[current] = []
            continue
        if current is not None:
            blocks[current].append(line)
    return {k: "\n".join(v) for k, v in blocks.items()}


def test_ac_build_010_tree_source_rows_and_pointer_provenance(tmp_path, monkeypatch, capsys):
    workspace = tmp_path / "ws"
    sources = workspace / "sources"
    sources.mkdir(parents=True)
    (sources / "orders.json").write_text(ORDERS_JSON, encoding="utf-8")

    db_path = tmp_path / "out.duckdb"
    (workspace / "factpull.toml").write_text(
        "[model]\n"
        "provider = \"none\"\n"
        "\n"
        "[output]\n"
        "duckdb_path = " + json.dumps(str(db_path)) + "\n",
        encoding="utf-8",
    )

    dmt_script, dmt_log = _make_fake_dmt(tmp_path)
    monkeypatch.setenv("FACTPULL_DMT", str(dmt_script))

    con = duckdb.connect(str(db_path))
    try:
        con.execute("CREATE TABLE main.orders (id INTEGER, customer VARCHAR)")
        con.execute(
            "CREATE TABLE main.orders_items (orders_items_id INTEGER, orders_id INTEGER, sku VARCHAR)"
        )
    finally:
        con.close()

    rc = build_task.main(["build", "--workspace", str(workspace)], repo_root=_tool_root())
    captured = capsys.readouterr()

    assert rc == 0, captured.out + "\n---\n" + captured.err
    out_lines = captured.out.splitlines()
    assert out_lines, captured.err
    assert out_lines[0] == "Read 2 table(s) from 1 source(s); skipped 0 source(s) of other kinds"

    model_file = workspace / "model" / "models" / "factpull.yml"
    assert model_file.is_file()
    text = model_file.read_text(encoding="utf-8")
    blocks = _entity_blocks(text)
    assert "orders" in blocks, text
    assert "orders_items" in blocks, text
    items_block = blocks["orders_items"]
    assert "foreign_keys:" in items_block, text
    assert ("ref('orders')" in items_block) or ("ref(''orders'')" in items_block), text
    assert "foreign_keys:" not in blocks["orders"], text

    con = duckdb.connect(str(db_path), read_only=True)
    try:
        orders = con.execute("SELECT id, customer FROM main.orders ORDER BY id").fetchall()
        items = con.execute(
            "SELECT orders_items_id, orders_id, sku FROM main.orders_items ORDER BY orders_items_id"
        ).fetchall()
        prov = con.execute(
            "SELECT entity, entity_key, field, source_id, location, quote, confidence "
            "FROM main.factpull_provenance"
        ).fetchall()
    finally:
        con.close()

    assert [tuple(r) for r in orders] == [(7, "Acme")]
    assert [tuple(r) for r in items] == [(1, 7, "A1"), (2, 7, "B2")]

    expected = (
        "orders_items",
        "2",
        "sku",
        "sources/orders.json",
        "pointer /data/0/items/1/sku",
        "B2",
    )
    matches = [r for r in prov if tuple(r[:6]) == expected]
    assert matches, prov
    assert any(float(r[6]) == 1.0 for r in matches), matches

    assert dmt_log.is_file()