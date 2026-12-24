# hotdocs-criterion: sha256:2e74c85b9c228bcfa5bcfd78cac9842198e3134c2428569268b9b4f21eef2ae7
import json
import os
import stat
import sys

import duckdb

import build_task


def make_fake_dmt(tmp_path):
    log_path = str(tmp_path / "dmt.log")
    template = str(tmp_path / "template.duckdb")
    script_path = tmp_path / "fake_dmt"
    src = (
        "#!" + sys.executable + "\n"
        "import os\n"
        "import shutil\n"
        "import sys\n"
        "LOG = " + repr(log_path) + "\n"
        "TEMPLATE = " + repr(template) + "\n"
        "arg = sys.argv[1] if len(sys.argv) > 1 else ''\n"
        "with open(LOG, 'a') as f:\n"
        "    f.write(arg + '\\n')\n"
        "if arg == 'apply' and os.path.exists(TEMPLATE):\n"
        "    path = None\n"
        "    with open('profiles.yml', encoding='utf-8') as f:\n"
        "        for line in f:\n"
        "            s = line.strip()\n"
        "            if s.startswith('path:'):\n"
        "                path = s[len('path:'):].strip()\n"
        "                if len(path) >= 2 and path[0] == path[-1] and path[0] in ('\"', \"'\"):\n"
        "                    path = path[1:-1]\n"
        "    if path:\n"
        "        shutil.copyfile(TEMPLATE, path)\n"
        "if arg == 'test':\n"
        "    print('Tests: 1 passed, 0 failed, 0 errored')\n"
        "sys.exit(0)\n"
    )
    script_path.write_text(src, encoding="utf-8")
    script_path.chmod(script_path.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return str(script_path), log_path


def make_workspace(tmp_path, filename, content):
    ws = tmp_path / "ws"
    (ws / "sources").mkdir(parents=True)
    duckdb_path = str(tmp_path / "out.duckdb")
    toml = (
        "[sources]\n"
        "paths = [\"sources\"]\n"
        "\n"
        "[model]\n"
        "provider = \"none\"\n"
        "\n"
        "[output]\n"
        "duckdb_path = " + json.dumps(duckdb_path) + "\n"
    )
    (ws / "factpull.toml").write_text(toml, encoding="utf-8")
    (ws / "sources" / filename).write_text(content, encoding="utf-8")
    return str(ws), duckdb_path


def make_template(tmp_path, statements):
    con = duckdb.connect(str(tmp_path / "template.duckdb"))
    try:
        for s in statements:
            con.execute(s)
    finally:
        con.close()


def entity_blocks(text):
    blocks = {}
    current = None
    for line in text.splitlines():
        if line.startswith("- name: "):
            current = line[len("- name: "):].strip().strip("'\"")
            blocks[current] = []
        elif current is not None:
            if line and not line.startswith(" ") and not line.startswith("-"):
                current = None
                continue
            blocks[current].append(line)
    return {k: "\n".join(v) for k, v in blocks.items()}


def test_nested_json_tables_rows_and_provenance(tmp_path, monkeypatch, capsys):
    dmt, log_path = make_fake_dmt(tmp_path)
    monkeypatch.setenv("FACTPULL_DMT", dmt)
    content = "{\"data\": [{\"id\": 7, \"customer\": \"Acme\", \"items\": [{\"sku\": \"A1\"}, {\"sku\": \"B2\"}]}]}"
    ws, duckdb_path = make_workspace(tmp_path, "orders.json", content)
    make_template(tmp_path, [
        "CREATE TABLE main.orders (id INTEGER, customer VARCHAR)",
        "CREATE TABLE main.orders_items (orders_items_id INTEGER, orders_id INTEGER, sku VARCHAR)",
    ])

    rc = build_task.main(["build", "--workspace", ws])
    out = capsys.readouterr().out
    assert rc == 0, out
    lines = out.splitlines()
    assert lines[0] == "Read 2 table(s) from 1 source(s); skipped 0 source(s) of other kinds"

    yml_path = os.path.join(ws, "model", "models", "factpull.yml")
    text = open(yml_path, encoding="utf-8").read()
    blocks = entity_blocks(text)
    assert "orders" in blocks
    assert "orders_items" in blocks
    items_block = blocks["orders_items"]
    assert "foreign_keys" in items_block
    assert ("ref('orders')" in items_block) or ("ref(''orders'')" in items_block)

    con = duckdb.connect(duckdb_path, read_only=True)
    try:
        orders = con.execute("SELECT id, customer FROM main.orders").fetchall()
        assert sorted(orders) == [(7, "Acme")]
        items = con.execute(
            "SELECT orders_items_id, orders_id, sku FROM main.orders_items"
        ).fetchall()
        assert sorted(items) == [(1, 7, "A1"), (2, 7, "B2")]
        rows = con.execute(
            "SELECT entity, entity_key, field, source_id, location, quote, confidence "
            "FROM main.factpull_provenance WHERE entity = ? AND entity_key = ? AND field = ?",
            ["orders_items", "2", "sku"],
        ).fetchall()
    finally:
        con.close()
    assert any(
        r[3] == "sources/orders.json"
        and r[4] == "pointer /data/0/items/1/sku"
        and r[5] == "B2"
        and r[6] == 1.0
        for r in rows
    ), rows


def test_root_pointer_location_is_document_root(tmp_path, monkeypatch, capsys):
    dmt, log_path = make_fake_dmt(tmp_path)
    monkeypatch.setenv("FACTPULL_DMT", dmt)
    content = "{\"title\": \"x\", \"tags\": [\"a\", \"b\"]}"
    ws, duckdb_path = make_workspace(tmp_path, "three.json", content)
    make_template(tmp_path, [
        "CREATE TABLE main.three (three_id INTEGER, title VARCHAR)",
        "CREATE TABLE main.three_tags (three_tags_id INTEGER, three_id INTEGER, value VARCHAR)",
    ])

    rc = build_task.main(["build", "--workspace", ws])
    out = capsys.readouterr().out
    assert rc == 0, out

    con = duckdb.connect(duckdb_path, read_only=True)
    try:
        rows = con.execute(
            "SELECT entity, entity_key, field, location FROM main.factpull_provenance"
        ).fetchall()
    finally:
        con.close()
    assert any(
        r[0] == "three" and r[1] == "1" and r[2] == "three_id" and r[3] == "document root"
        for r in rows
    ), rows
    assert any(
        r[0] == "three" and r[2] == "title" and r[3] == "pointer /title"
        for r in rows
    ), rows
    assert not any(r[3] == "pointer " for r in rows), rows