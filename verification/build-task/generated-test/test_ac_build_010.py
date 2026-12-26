# hotdocs-criterion: sha256:a0a3389d679a4aa50a95e2d99c8f411fe080fed1e5e3bd7ed13c1f24bbfbb3b5
import json
import os
import stat
import sys

import duckdb

import build_task


def make_fake_dmt(tmp_path):
    log_path = str(tmp_path / "dmt.log")
    template = str(tmp_path / "template.duckdb")
    script = tmp_path / "fake_dmt.py"
    src = (
        "#!" + sys.executable + "\n"
        "import os\n"
        "import shutil\n"
        "import sys\n"
        "LOG = " + repr(log_path) + "\n"
        "TEMPLATE = " + repr(template) + "\n"
        "arg = sys.argv[1] if len(sys.argv) > 1 else ''\n"
        "with open(LOG, 'a', encoding='utf-8') as f:\n"
        "    f.write(arg + '\\n')\n"
        "if arg == 'apply' and os.path.exists(TEMPLATE):\n"
        "    path = None\n"
        "    with open('profiles.yml', encoding='utf-8') as f:\n"
        "        for line in f:\n"
        "            s = line.strip()\n"
        "            if s.startswith('path:'):\n"
        "                path = s[len('path:'):].strip()\n"
        "                if len(path) >= 2 and path[0] == path[-1] and path[0] in ('\\'', '\"'):\n"
        "                    path = path[1:-1]\n"
        "                break\n"
        "    if path:\n"
        "        shutil.copyfile(TEMPLATE, path)\n"
        "if arg == 'test':\n"
        "    print('Tests: 1 passed, 0 failed, 0 errored')\n"
        "sys.exit(0)\n"
    )
    script.write_text(src, encoding="utf-8")
    script.chmod(script.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return str(script), log_path


def make_workspace(tmp_path, file_name, content):
    w = tmp_path / "ws"
    (w / "sources").mkdir(parents=True)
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
    (w / "factpull.toml").write_text(toml, encoding="utf-8")
    (w / "sources" / file_name).write_text(content, encoding="utf-8")
    return str(w), duckdb_path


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


def test_tree_tables_rows_and_provenance_from_table_ingest(tmp_path, monkeypatch, capsys):
    dmt, log_path = make_fake_dmt(tmp_path)
    monkeypatch.setenv("FACTPULL_DMT", dmt)
    content = "{\"data\": [{\"id\": 7, \"customer\": \"Acme\", \"items\": [{\"sku\": \"A1\"}, {\"sku\": \"B2\"}]}]}"
    w, duckdb_path = make_workspace(tmp_path, "orders.json", content)
    make_template(tmp_path, [
        "CREATE TABLE main.orders (id INTEGER, customer VARCHAR)",
        "CREATE TABLE main.orders_items (orders_items_id INTEGER, orders_id INTEGER, sku VARCHAR)",
    ])

    rc = build_task.main(["build", "--workspace", w])
    out = capsys.readouterr().out

    assert rc == 0
    assert out.splitlines()[0] == "Read 2 table(s) from 1 source(s); skipped 0 source(s) of other kinds"

    yml_path = os.path.join(w, "model", "models", "factpull.yml")
    text = open(yml_path, encoding="utf-8").read()
    blocks = entity_blocks(text)
    assert "orders" in blocks
    assert "orders_items" in blocks
    items_block = blocks["orders_items"]
    assert "foreign_keys:" in items_block
    assert ("ref('orders')" in items_block) or ("ref(''orders'')" in items_block)

    con = duckdb.connect(duckdb_path, read_only=True)
    try:
        orders = con.execute("SELECT id, customer FROM main.orders ORDER BY id").fetchall()
        items = con.execute(
            "SELECT orders_items_id, orders_id, sku FROM main.orders_items ORDER BY orders_items_id"
        ).fetchall()
        prov = con.execute(
            "SELECT source_id, location, quote, confidence FROM main.factpull_provenance "
            "WHERE entity = 'orders_items' AND entity_key = '2' AND field = 'sku'"
        ).fetchall()
    finally:
        con.close()

    assert [tuple(r) for r in orders] == [(7, "Acme")]
    assert [tuple(r) for r in items] == [(1, 7, "A1"), (2, 7, "B2")]
    assert any(
        r[0] == "sources/orders.json"
        and r[1] == "pointer /data/0/items/1/sku"
        and r[2] == "B2"
        and r[3] == 1.0
        for r in prov
    ), prov


def test_document_root_and_title_pointers(tmp_path, monkeypatch, capsys):
    dmt, log_path = make_fake_dmt(tmp_path)
    monkeypatch.setenv("FACTPULL_DMT", dmt)
    content = "{\"title\": \"x\", \"tags\": [\"a\", \"b\"]}"
    w, duckdb_path = make_workspace(tmp_path, "three.json", content)
    make_template(tmp_path, [
        "CREATE TABLE main.three (three_id INTEGER, title VARCHAR)",
        "CREATE TABLE main.three_tags (three_tags_id INTEGER, three_id INTEGER, value VARCHAR)",
    ])

    rc = build_task.main(["build", "--workspace", w])
    capsys.readouterr()

    assert rc == 0

    con = duckdb.connect(duckdb_path, read_only=True)
    try:
        rows = con.execute(
            "SELECT entity, entity_key, field, location FROM main.factpull_provenance"
        ).fetchall()
    finally:
        con.close()

    rows = [tuple(r) for r in rows]
    assert any(
        r[0] == "three" and r[1] == "1" and r[2] == "three_id" and r[3] == "document root"
        for r in rows
    ), rows
    assert any(
        r[0] == "three" and r[2] == "title" and r[3] == "pointer /title" for r in rows
    ), rows
    assert not any(r[3] == "pointer " for r in rows), rows