# hotdocs-criterion: sha256:6ac587771e64f2ce728221dd4bcf0cf3348692437405721962665c9d403c76cd
import json
import os
import stat
import sys

import duckdb

import build_task


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _make_fake_dmt(tmp_path):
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
        "                if len(path) >= 2 and path[0] == path[-1] and path[0] in ('\"', \"'\"):\n"
        "                    path = path[1:-1]\n"
        "    if path:\n"
        "        shutil.copyfile(TEMPLATE, path)\n"
        "if arg == 'test':\n"
        "    print('Tests: 1 passed, 0 failed, 0 errored')\n"
        "sys.exit(0)\n"
    )
    script.write_text(src, encoding="utf-8")
    script.chmod(script.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return str(script), log_path


def _make_workspace(tmp_path, file_name, content):
    w = tmp_path / "ws"
    (w / "sources").mkdir(parents=True)
    duckdb_path = str(tmp_path / "out.duckdb")
    toml = (
        "[model]\n"
        "provider = \"none\"\n"
        "\n"
        "[output]\n"
        "duckdb_path = " + json.dumps(duckdb_path) + "\n"
    )
    (w / "factpull.toml").write_text(toml, encoding="utf-8")
    (w / "sources" / file_name).write_text(content, encoding="utf-8")
    return str(w), duckdb_path


def _make_template(tmp_path, statements):
    con = duckdb.connect(str(tmp_path / "template.duckdb"))
    try:
        for s in statements:
            con.execute(s)
    finally:
        con.close()


def _entity_blocks(text):
    blocks = {}
    current = None
    lines = []
    for line in text.splitlines():
        if line.startswith("- name: "):
            if current is not None:
                blocks[current] = "\n".join(lines)
            current = line[len("- name: "):].strip().strip("'\"")
            lines = [line]
        elif current is not None:
            lines.append(line)
    if current is not None:
        blocks[current] = "\n".join(lines)
    return blocks


def test_nested_json_tables_rows_and_provenance(tmp_path, monkeypatch, capsys):
    content = "{\"data\": [{\"id\": 7, \"customer\": \"Acme\", \"items\": [{\"sku\": \"A1\"}, {\"sku\": \"B2\"}]}]}"
    w, duckdb_path = _make_workspace(tmp_path, "orders.json", content)
    dmt, log_path = _make_fake_dmt(tmp_path)
    monkeypatch.setenv("FACTPULL_DMT", dmt)
    _make_template(tmp_path, [
        "CREATE TABLE main.orders (id INTEGER, customer VARCHAR)",
        "CREATE TABLE main.orders_items (orders_items_id INTEGER, orders_id INTEGER, sku VARCHAR)",
    ])

    rc = build_task.main(["build", "--workspace", w])
    out = capsys.readouterr().out

    assert rc == 0, out
    assert out.splitlines()[0] == "Read 2 table(s) from 1 source(s); skipped 0 source(s) of other kinds"

    model_text = open(os.path.join(w, "model", "models", "factpull.yml"), encoding="utf-8").read()
    blocks = _entity_blocks(model_text)
    assert "orders" in blocks, model_text
    assert "orders_items" in blocks, model_text
    items_block = blocks["orders_items"]
    assert "foreign_keys:" in items_block, model_text
    assert ("ref('orders')" in items_block) or ("ref(''orders'')" in items_block), model_text

    con = duckdb.connect(duckdb_path, read_only=True)
    try:
        orders = con.execute("SELECT id, customer FROM main.orders ORDER BY id").fetchall()
        items = con.execute(
            "SELECT orders_items_id, orders_id, sku FROM main.orders_items ORDER BY orders_items_id"
        ).fetchall()
        prov = con.execute(
            "SELECT count(*) FROM main.factpull_provenance WHERE entity = ? AND entity_key = ? "
            "AND field = ? AND source_id = ? AND location = ? AND quote = ? AND confidence = 1.0",
            ["orders_items", "2", "sku", "sources/orders.json", "pointer /data/0/items/1/sku", "B2"],
        ).fetchone()[0]
    finally:
        con.close()

    assert orders == [(7, "Acme")]
    assert items == [(1, 7, "A1"), (2, 7, "B2")]
    assert prov >= 1


def test_document_root_and_pointer_locations(tmp_path, monkeypatch):
    content = "{\"title\": \"x\", \"tags\": [\"a\", \"b\"]}"
    w, duckdb_path = _make_workspace(tmp_path, "three.json", content)
    dmt, log_path = _make_fake_dmt(tmp_path)
    monkeypatch.setenv("FACTPULL_DMT", dmt)
    _make_template(tmp_path, [
        "CREATE TABLE main.three (three_id INTEGER, title VARCHAR)",
        "CREATE TABLE main.three_tags (three_tags_id INTEGER, three_id INTEGER, value VARCHAR)",
    ])

    rc = build_task.main(["build", "--workspace", w])
    assert rc == 0

    con = duckdb.connect(duckdb_path, read_only=True)
    try:
        root = con.execute(
            "SELECT count(*) FROM main.factpull_provenance WHERE entity = ? AND entity_key = ? "
            "AND field = ? AND location = ?",
            ["three", "1", "three_id", "document root"],
        ).fetchone()[0]
        title = con.execute(
            "SELECT count(*) FROM main.factpull_provenance WHERE entity = ? AND field = ? AND location = ?",
            ["three", "title", "pointer /title"],
        ).fetchone()[0]
        empty_pointer = con.execute(
            "SELECT count(*) FROM main.factpull_provenance WHERE location = ?",
            ["pointer "],
        ).fetchone()[0]
    finally:
        con.close()

    assert root >= 1
    assert title >= 1
    assert empty_pointer == 0