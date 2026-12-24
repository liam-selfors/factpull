# hotdocs-criterion: sha256:e0c739313a013c3edc794127aef15b1d605f03de611fb787320d74d22bdaaa62
import os
import stat
import sys

import duckdb

import build_task


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _write_fake_dmt(tmp_path):
    log_path = str(tmp_path / "dmt.log")
    template = str(tmp_path / "template.duckdb")
    lines = [
        "#!" + sys.executable,
        "import os",
        "import shutil",
        "import sys",
        "LOG = " + repr(log_path),
        "TEMPLATE = " + repr(template),
        "cmd = sys.argv[1] if len(sys.argv) > 1 else ''",
        "with open(LOG, 'a', encoding='utf-8') as f:",
        "    f.write(cmd + '\\n')",
        "if cmd == 'apply' and os.path.exists(TEMPLATE):",
        "    target = None",
        "    with open('profiles.yml', encoding='utf-8') as f:",
        "        for line in f:",
        "            s = line.strip()",
        "            if s.startswith('path:'):",
        "                v = s[len('path:'):].strip()",
        "                if len(v) >= 2 and v[0] == v[-1] and v[0] in ('\"', \"'\"):",
        "                    v = v[1:-1]",
        "                target = v",
        "                break",
        "    if target:",
        "        if os.path.exists(target):",
        "            os.remove(target)",
        "        shutil.copyfile(TEMPLATE, target)",
        "if cmd == 'test':",
        "    print('Tests: 1 passed, 0 failed, 0 errored')",
        "sys.exit(0)",
        "",
    ]
    script = tmp_path / "fake_dmt"
    script.write_text("\n".join(lines), encoding="utf-8")
    script.chmod(script.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return str(script), log_path


def _make_workspace(tmp_path, source_name, source_text):
    ws = tmp_path / "ws"
    (ws / "sources").mkdir(parents=True)
    (ws / "sources" / source_name).write_text(source_text, encoding="utf-8")
    duckdb_path = str(tmp_path / "out.duckdb")
    toml = (
        "[sources]\n"
        "paths = [\"sources\"]\n"
        "\n"
        "[model]\n"
        "provider = \"none\"\n"
        "\n"
        "[output]\n"
        "duckdb_path = '" + duckdb_path + "'\n"
    )
    (ws / "factpull.toml").write_text(toml, encoding="utf-8")
    return str(ws), duckdb_path


def _make_template(tmp_path, statements):
    con = duckdb.connect(str(tmp_path / "template.duckdb"))
    try:
        for s in statements:
            con.execute(s)
        con.execute("CHECKPOINT")
    finally:
        con.close()


def _rows(duckdb_path, sql):
    con = duckdb.connect(duckdb_path, read_only=True)
    try:
        return con.execute(sql).fetchall()
    finally:
        con.close()


def _provenance(duckdb_path):
    return _rows(
        duckdb_path,
        "SELECT entity, entity_key, field, source_id, location, quote, confidence "
        "FROM main.factpull_provenance",
    )


def _unquote(v):
    v = v.strip()
    if len(v) >= 2 and v[0] == "'" and v[-1] == "'":
        return v[1:-1].replace("''", "'")
    if len(v) >= 2 and v[0] == '"' and v[-1] == '"':
        return v[1:-1]
    return v


def _entity_blocks(text):
    blocks = {}
    current = None
    for line in text.splitlines():
        if line.startswith("- name:"):
            current = _unquote(line[len("- name:"):])
            blocks[current] = []
            continue
        if current is not None and line and not line.startswith(" ") and not line.startswith("-"):
            current = None
            continue
        if current is not None:
            blocks[current].append(line)
    return blocks


def test_tree_source_rows_and_provenance(tmp_path, monkeypatch, capsys):
    dmt, log_path = _write_fake_dmt(tmp_path)
    monkeypatch.setenv("FACTPULL_DMT", dmt)
    source = '{"data": [{"id": 7, "customer": "Acme", "items": [{"sku": "A1"}, {"sku": "B2"}]}]}'
    ws, duckdb_path = _make_workspace(tmp_path, "orders.json", source)
    _make_template(tmp_path, [
        "CREATE TABLE main.orders (id INTEGER, customer VARCHAR)",
        "CREATE TABLE main.orders_items (orders_items_id INTEGER, orders_id INTEGER, sku VARCHAR)",
    ])

    rc = build_task.main(["build", "--workspace", ws])
    out = capsys.readouterr().out

    assert rc == 0
    assert out.splitlines()[0] == "Read 2 table(s) from 1 source(s); skipped 0 source(s) of other kinds"

    model_text = (
        open(os.path.join(ws, "model", "models", "factpull.yml"), encoding="utf-8").read()
    )
    blocks = _entity_blocks(model_text)
    assert "orders" in blocks
    assert "orders_items" in blocks
    refs = [
        _unquote(line.strip()[len("references:"):])
        for line in blocks["orders_items"]
        if line.strip().startswith("references:")
    ]
    assert "ref('orders')" in refs

    orders = _rows(duckdb_path, "SELECT id, customer FROM main.orders")
    assert sorted(orders) == [(7, "Acme")]
    items = _rows(duckdb_path, "SELECT orders_items_id, orders_id, sku FROM main.orders_items")
    assert sorted(items) == [(1, 7, "A1"), (2, 7, "B2")]

    prov = _provenance(duckdb_path)
    assert (
        "orders_items", "2", "sku", "sources/orders.json",
        "pointer /data/0/items/1/sku", "B2", 1.0,
    ) in prov


def test_tree_source_document_root_location(tmp_path, monkeypatch, capsys):
    dmt, log_path = _write_fake_dmt(tmp_path)
    monkeypatch.setenv("FACTPULL_DMT", dmt)
    source = '{"title": "x", "tags": ["a", "b"]}'
    ws, duckdb_path = _make_workspace(tmp_path, "three.json", source)
    _make_template(tmp_path, [
        "CREATE TABLE main.three (three_id INTEGER, title VARCHAR)",
        "CREATE TABLE main.three_tags (three_tags_id INTEGER, three_id INTEGER, value VARCHAR)",
    ])

    rc = build_task.main(["build", "--workspace", ws])
    capsys.readouterr()

    assert rc == 0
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