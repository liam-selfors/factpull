# hotdocs-criterion: sha256:1345e026e0a4d67d98c52084c9a3e66bf19317467ea03af15ec22213ba7e66b9
import os
import stat
import sys

import duckdb

import build_task


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _write_fake_dmt(tmp_path):
    log_path = str(tmp_path / "dmt.log")
    template_path = str(tmp_path / "template.duckdb")
    script_path = tmp_path / "fake_dmt.py"
    lines = [
        "#!" + sys.executable,
        "import os",
        "import shutil",
        "import sys",
        "LOG = " + repr(log_path),
        "TEMPLATE = " + repr(template_path),
        "cmd = sys.argv[1] if len(sys.argv) > 1 else ''",
        "with open(LOG, 'a', encoding='utf-8') as f:",
        "    f.write(cmd + '\\n')",
        "if cmd == 'apply' and os.path.exists(TEMPLATE):",
        "    path = None",
        "    with open('profiles.yml', encoding='utf-8') as f:",
        "        for line in f:",
        "            s = line.strip()",
        "            if s.startswith('path:'):",
        "                v = s[len('path:'):].strip()",
        "                if len(v) >= 2 and v[0] == v[-1] and v[0] == \"'\":",
        "                    v = v[1:-1].replace(\"''\", \"'\")",
        "                elif len(v) >= 2 and v[0] == v[-1] and v[0] == '\"':",
        "                    v = v[1:-1]",
        "                path = v",
        "                break",
        "    if path:",
        "        shutil.copyfile(TEMPLATE, path)",
        "if cmd == 'test':",
        "    print('Tests: 1 passed, 0 failed, 0 errored')",
        "sys.exit(0)",
    ]
    script_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    mode = os.stat(script_path).st_mode
    os.chmod(script_path, mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return str(script_path), log_path


def _make_workspace(tmp_path, source_name, source_text):
    ws = tmp_path / "ws"
    (ws / "sources").mkdir(parents=True)
    duckdb_path = str(tmp_path / "factpull.duckdb")
    toml = "[output]\n" + "duckdb_path = " + _toml_str(duckdb_path) + "\n"
    (ws / "factpull.toml").write_text(toml, encoding="utf-8")
    (ws / "sources" / source_name).write_text(source_text, encoding="utf-8")
    return str(ws), duckdb_path


def _toml_str(value):
    return '"' + value.replace("\\", "\\\\").replace('"', '\\"') + '"'


def _make_template(tmp_path, statements):
    con = duckdb.connect(str(tmp_path / "template.duckdb"))
    try:
        for s in statements:
            con.execute(s)
    finally:
        con.close()


def _unquote(v):
    v = v.strip()
    if len(v) >= 2 and v[0] == v[-1] == "'":
        return v[1:-1].replace("''", "'")
    if len(v) >= 2 and v[0] == v[-1] == '"':
        return v[1:-1].replace('\\"', '"')
    return v


def _entity_blocks(text):
    lines = text.splitlines()
    entity_indent = None
    blocks = {}
    current = None
    for line in lines:
        stripped = line.lstrip(" ")
        indent = len(line) - len(stripped)
        if stripped.startswith("- name:") and (entity_indent is None or indent == entity_indent):
            if entity_indent is None:
                entity_indent = indent
            current = _unquote(stripped[len("- name:"):])
            blocks[current] = []
            continue
        if current is not None:
            if stripped and indent <= (entity_indent or 0) and not stripped.startswith("-"):
                current = None
                continue
            blocks[current].append(line)
    return blocks


def test_ac_build_010_tree_source_rows_and_provenance(tmp_path, monkeypatch, capsys):
    dmt, log_path = _write_fake_dmt(tmp_path)
    monkeypatch.setenv("FACTPULL_DMT", dmt)
    source_text = '{"data": [{"id": 7, "customer": "Acme", "items": [{"sku": "A1"}, {"sku": "B2"}]}]}'
    ws, duckdb_path = _make_workspace(tmp_path, "orders.json", source_text)
    _make_template(tmp_path, [
        "CREATE TABLE main.orders (id INTEGER, customer VARCHAR)",
        "CREATE TABLE main.orders_items (orders_items_id INTEGER, orders_id INTEGER, sku VARCHAR)",
    ])

    rc = build_task.main(["build", "--workspace", ws])
    out = capsys.readouterr().out

    assert rc == 0
    assert out.splitlines()[0] == "Read 2 table(s) from 1 source(s); skipped 0 source(s) of other kinds"

    model_text = (tmp_path / "ws" / "model" / "models" / "factpull.yml").read_text(encoding="utf-8")
    blocks = _entity_blocks(model_text)
    assert "orders" in blocks
    assert "orders_items" in blocks
    oi = blocks["orders_items"]
    assert any(l.strip().startswith("foreign_keys:") for l in oi)
    refs = []
    for l in oi:
        s = l.strip().lstrip("- ").strip()
        if s.startswith("references:"):
            refs.append(_unquote(s[len("references:"):]))
    assert "ref('orders')" in refs

    con = duckdb.connect(duckdb_path, read_only=True)
    try:
        orders = con.execute("SELECT id, customer FROM main.orders ORDER BY id").fetchall()
        assert orders == [(7, "Acme")]
        items = con.execute(
            "SELECT orders_items_id, orders_id, sku FROM main.orders_items ORDER BY orders_items_id"
        ).fetchall()
        assert items == [(1, 7, "A1"), (2, 7, "B2")]
        prov = con.execute(
            "SELECT entity, entity_key, field, source_id, location, quote, confidence "
            "FROM main.factpull_provenance "
            "WHERE entity = 'orders_items' AND entity_key = '2' AND field = 'sku'"
        ).fetchall()
    finally:
        con.close()
    assert (
        "orders_items", "2", "sku", "sources/orders.json",
        "pointer /data/0/items/1/sku", "B2", 1.0,
    ) in prov


def test_ac_build_010_document_root_location(tmp_path, monkeypatch, capsys):
    dmt, log_path = _write_fake_dmt(tmp_path)
    monkeypatch.setenv("FACTPULL_DMT", dmt)
    source_text = '{"title": "x", "tags": ["a", "b"]}'
    ws, duckdb_path = _make_workspace(tmp_path, "three.json", source_text)
    _make_template(tmp_path, [
        "CREATE TABLE main.three (three_id INTEGER, title VARCHAR)",
        "CREATE TABLE main.three_tags (three_tags_id INTEGER, three_id INTEGER, value VARCHAR)",
    ])

    rc = build_task.main(["build", "--workspace", ws])
    capsys.readouterr()

    assert rc == 0

    con = duckdb.connect(duckdb_path, read_only=True)
    try:
        root_rows = con.execute(
            "SELECT count(*) FROM main.factpull_provenance "
            "WHERE entity = 'three' AND entity_key = '1' AND field = 'three_id' "
            "AND location = 'document root'"
        ).fetchone()[0]
        title_rows = con.execute(
            "SELECT count(*) FROM main.factpull_provenance "
            "WHERE entity = 'three' AND field = 'title' AND location = 'pointer /title'"
        ).fetchone()[0]
        empty_pointer = con.execute(
            "SELECT count(*) FROM main.factpull_provenance WHERE location = 'pointer '"
        ).fetchone()[0]
    finally:
        con.close()
    assert root_rows >= 1
    assert title_rows >= 1
    assert empty_pointer == 0