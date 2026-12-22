# hotdocs-criterion: sha256:3537babc2977b6a2805ea072e05badcedc5f6ae995678e0535ba1639e5ecd62d
import json
import os
import stat
import sys

import duckdb

import build_task


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _write_fake_dmt(tmp_path):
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
        "if arg == 'apply' and os.path.exists(TEMPLATE):\n"
        "    target = None\n"
        "    with open('profiles.yml', encoding='utf-8') as f:\n"
        "        for line in f:\n"
        "            s = line.strip()\n"
        "            if s.startswith('path:'):\n"
        "                target = s[len('path:'):].strip()\n"
        "                if len(target) >= 2 and target[0] == target[-1] and target[0] in ('\"', \"'\"):\n"
        "                    target = target[1:-1]\n"
        "                break\n"
        "    if target:\n"
        "        shutil.copyfile(TEMPLATE, target)\n"
        "if arg == 'test':\n"
        "    print('Tests: 1 passed, 0 failed, 0 errored')\n"
        "sys.exit(0)\n"
    )
    script.write_text(src, encoding="utf-8")
    script.chmod(script.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return script, log_path


def _make_workspace(tmp_path, source_name, source_text):
    w = tmp_path / "ws"
    (w / "sources").mkdir(parents=True)
    duckdb_path = tmp_path / "out.duckdb"
    toml = (
        "[model]\n"
        "provider = \"none\"\n"
        "\n"
        "[output]\n"
        "duckdb_path = " + json.dumps(str(duckdb_path)) + "\n"
    )
    (w / "factpull.toml").write_text(toml, encoding="utf-8")
    (w / "sources" / source_name).write_text(source_text, encoding="utf-8")
    return w, duckdb_path


def _make_template(tmp_path, statements):
    con = duckdb.connect(str(tmp_path / "template.duckdb"))
    try:
        for sql in statements:
            con.execute(sql)
    finally:
        con.close()


def _entity_blocks(text):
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


def _provenance(duckdb_path):
    con = duckdb.connect(str(duckdb_path), read_only=True)
    try:
        return con.execute(
            "SELECT entity, entity_key, field, source_id, location, quote, confidence "
            "FROM main.factpull_provenance"
        ).fetchall()
    finally:
        con.close()


def test_ac_build_010_tree_rows_and_provenance(tmp_path, monkeypatch, capsys):
    source = '{"data": [{"id": 7, "customer": "Acme", "items": [{"sku": "A1"}, {"sku": "B2"}]}]}'
    w, duckdb_path = _make_workspace(tmp_path, "orders.json", source)
    script, _log = _write_fake_dmt(tmp_path)
    monkeypatch.setenv("FACTPULL_DMT", str(script))
    _make_template(tmp_path, [
        "CREATE TABLE main.orders (id INTEGER, customer VARCHAR)",
        "CREATE TABLE main.orders_items (orders_items_id INTEGER, orders_id INTEGER, sku VARCHAR)",
    ])

    rc = build_task.main(["build", "--workspace", str(w)])
    out = capsys.readouterr().out

    assert rc == 0, out
    lines = out.splitlines()
    assert lines[0] == "Read 2 table(s) from 1 source(s); skipped 0 source(s) of other kinds"

    model_text = (w / "model" / "models" / "factpull.yml").read_text(encoding="utf-8")
    blocks = _entity_blocks(model_text)
    assert "orders" in blocks
    assert "orders_items" in blocks
    items_block = blocks["orders_items"]
    assert "foreign_keys:" in items_block
    assert (
        "references: ref('orders')" in items_block
        or "references: \"ref('orders')\"" in items_block
        or "references: 'ref(''orders'')'" in items_block
    ), items_block

    con = duckdb.connect(str(duckdb_path), read_only=True)
    try:
        orders = con.execute("SELECT id, customer FROM main.orders").fetchall()
        items = con.execute(
            "SELECT orders_items_id, orders_id, sku FROM main.orders_items ORDER BY orders_items_id"
        ).fetchall()
    finally:
        con.close()
    assert orders == [(7, "Acme")]
    assert items == [(1, 7, "A1"), (2, 7, "B2")]

    prov = _provenance(duckdb_path)
    assert (
        "orders_items", "2", "sku", "sources/orders.json",
        "pointer /data/0/items/1/sku", "B2", 1.0,
    ) in prov, prov


def test_ac_build_010_document_root_location(tmp_path, monkeypatch, capsys):
    source = '{"title": "x", "tags": ["a", "b"]}'
    w, duckdb_path = _make_workspace(tmp_path, "three.json", source)
    script, _log = _write_fake_dmt(tmp_path)
    monkeypatch.setenv("FACTPULL_DMT", str(script))
    # The criterion lists main.three_tags (three_id, value); per tree-flattener's
    # documented rules a child table always gets its generated key column
    # (three_tags_id) first, so the template carries it too for the load to fit.
    _make_template(tmp_path, [
        "CREATE TABLE main.three (three_id INTEGER, title VARCHAR)",
        "CREATE TABLE main.three_tags (three_tags_id INTEGER, three_id INTEGER, value VARCHAR)",
    ])

    rc = build_task.main(["build", "--workspace", str(w)])
    out = capsys.readouterr().out
    assert rc == 0, out

    prov = _provenance(duckdb_path)
    assert any(
        r[0] == "three" and r[1] == "1" and r[2] == "three_id" and r[4] == "document root"
        for r in prov
    ), prov
    assert any(
        r[0] == "three" and r[2] == "title" and r[4] == "pointer /title"
        for r in prov
    ), prov
    assert not any(r[4] == "pointer " for r in prov), prov