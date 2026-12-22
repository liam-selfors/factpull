# hotdocs-criterion: sha256:211fe1f87e62e056eb9615ba8f59ea5376db336144ce91ff8b1db594970a053e
"""AC-BUILD-010 (covers R-BUILD-002): rows and provenance of tree sources.

Note on the second scenario: the criterion lists main.three_tags as
(three_id INTEGER, value VARCHAR). tree-flattener's "Key" step gives every
child table a key, so the batch for three_tags has the columns
three_tags_id, three_id and value. The template table here therefore also
has three_tags_id INTEGER. Without that column the load into the database
would fail, and the criterion's Then clause, which is about the provenance
rows, could not be reached.
"""

import json
import os
import stat
import sys

import duckdb

import build_task


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def make_fake_dmt(tmp_path):
    log_path = tmp_path / "dmt.log"
    template = tmp_path / "template.duckdb"
    script = tmp_path / "fake_dmt"
    src = (
        "#!" + sys.executable + "\n"
        "import os\n"
        "import shutil\n"
        "import sys\n"
        "LOG = " + repr(str(log_path)) + "\n"
        "TEMPLATE = " + repr(str(template)) + "\n"
        "arg = sys.argv[1] if len(sys.argv) > 1 else ''\n"
        "with open(LOG, 'a', encoding='utf-8') as f:\n"
        "    f.write(arg + '\\n')\n"
        "if arg == 'plan':\n"
        "    os.makedirs('target', exist_ok=True)\n"
        "    with open(os.path.join('target', 'plan.json'), 'w', encoding='utf-8') as f:\n"
        "        f.write(" + repr('{"steps": []}') + ")\n"
        "if arg == 'apply' and os.path.exists(TEMPLATE):\n"
        "    path = None\n"
        "    with open('profiles.yml', encoding='utf-8') as f:\n"
        "        for line in f:\n"
        "            s = line.strip()\n"
        "            if s.startswith('path:'):\n"
        "                path = s[len('path:'):].strip()\n"
        "                if len(path) >= 2 and path[0] == path[-1] and path[0] in '\\'\"':\n"
        "                    path = path[1:-1]\n"
        "    if path:\n"
        "        shutil.copyfile(TEMPLATE, path)\n"
        "if arg == 'test':\n"
        "    print('Tests: 1 passed, 0 failed, 0 errored')\n"
        "sys.exit(0)\n"
    )
    script.write_text(src, encoding="utf-8")
    os.chmod(script, os.stat(script).st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return script, template, log_path


def make_workspace(tmp_path, file_name, content):
    ws = tmp_path / "ws"
    (ws / "sources").mkdir(parents=True)
    db_path = tmp_path / "out.duckdb"
    toml = (
        "[model]\n"
        "provider = \"none\"\n"
        "\n"
        "[output]\n"
        "duckdb_path = " + json.dumps(str(db_path)) + "\n"
    )
    (ws / "factpull.toml").write_text(toml, encoding="utf-8")
    (ws / "sources" / file_name).write_text(content, encoding="utf-8")
    return ws, db_path


def make_template(template, statements):
    con = duckdb.connect(str(template))
    try:
        for stmt in statements:
            con.execute(stmt)
    finally:
        con.close()


def entity_blocks(text):
    blocks = {}
    current = None
    for line in text.splitlines():
        if line.startswith("- name: "):
            current = line[len("- name: "):].strip().strip("'\"")
            blocks[current] = []
        elif current is not None and line.startswith(" "):
            blocks[current].append(line)
        else:
            current = None
    return blocks


def provenance_rows(db_path):
    con = duckdb.connect(str(db_path), read_only=True)
    try:
        return con.execute(
            "SELECT entity, entity_key, field, source_id, location, quote, confidence "
            "FROM main.factpull_provenance"
        ).fetchall()
    finally:
        con.close()


def test_orders_json_rows_and_provenance(tmp_path, monkeypatch, capsys):
    script, template, log_path = make_fake_dmt(tmp_path)
    monkeypatch.setenv("FACTPULL_DMT", str(script))
    content = '{"data": [{"id": 7, "customer": "Acme", "items": [{"sku": "A1"}, {"sku": "B2"}]}]}'
    ws, db_path = make_workspace(tmp_path, "orders.json", content)
    make_template(template, [
        "CREATE TABLE main.orders (id INTEGER, customer VARCHAR)",
        "CREATE TABLE main.orders_items (orders_items_id INTEGER, orders_id INTEGER, sku VARCHAR)",
    ])

    code = build_task.main(["build", "--workspace", str(ws)])
    out = capsys.readouterr().out

    assert code == 0, out
    assert out.splitlines()[0] == "Read 2 table(s) from 1 source(s); skipped 0 source(s) of other kinds"

    model_text = (ws / "model" / "models" / "factpull.yml").read_text(encoding="utf-8")
    blocks = entity_blocks(model_text)
    assert "orders" in blocks
    assert "orders_items" in blocks
    ref_forms = {"ref('orders')", "\"ref('orders')\"", "'ref(''orders'')'"}
    items_block = blocks["orders_items"]
    assert any(l.strip() == "foreign_keys:" for l in items_block)
    refs = [l.split("references:", 1)[1].strip() for l in items_block if "references:" in l]
    assert any(r in ref_forms for r in refs), refs

    con = duckdb.connect(str(db_path), read_only=True)
    try:
        orders = con.execute("SELECT id, customer FROM main.orders").fetchall()
        items = con.execute(
            "SELECT orders_items_id, orders_id, sku FROM main.orders_items ORDER BY orders_items_id"
        ).fetchall()
    finally:
        con.close()
    assert orders == [(7, "Acme")]
    assert items == [(1, 7, "A1"), (2, 7, "B2")]

    rows = provenance_rows(db_path)
    assert (
        "orders_items", "2", "sku", "sources/orders.json",
        "pointer /data/0/items/1/sku", "B2", 1.0,
    ) in rows, rows


def test_document_root_and_pointer_locations(tmp_path, monkeypatch, capsys):
    script, template, log_path = make_fake_dmt(tmp_path)
    monkeypatch.setenv("FACTPULL_DMT", str(script))
    content = '{"title": "x", "tags": ["a", "b"]}'
    ws, db_path = make_workspace(tmp_path, "three.json", content)
    make_template(template, [
        "CREATE TABLE main.three (three_id INTEGER, title VARCHAR)",
        "CREATE TABLE main.three_tags (three_tags_id INTEGER, three_id INTEGER, value VARCHAR)",
    ])

    code = build_task.main(["build", "--workspace", str(ws)])
    out = capsys.readouterr().out

    assert code == 0, out

    rows = provenance_rows(db_path)
    assert any(
        r[0] == "three" and r[1] == "1" and r[2] == "three_id" and r[4] == "document root"
        for r in rows
    ), rows
    assert any(
        r[0] == "three" and r[2] == "title" and r[4] == "pointer /title"
        for r in rows
    ), rows
    assert not any(r[4] == "pointer " for r in rows), rows