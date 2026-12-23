# hotdocs-criterion: sha256:700ef6577e04adaff2e2fa9bb7dea67b28ff703bcd2fdff9f5d61b660455022e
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
    script = tmp_path / "fake_dmt"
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


def _make_workspace(tmp_path, monkeypatch, file_name, content, ddl):
    ws = tmp_path / "ws"
    (ws / "sources").mkdir(parents=True)
    duckdb_path = str(tmp_path / "out.duckdb")
    toml = (
        "[model]\n"
        "provider = \"none\"\n"
        "\n"
        "[output]\n"
        "duckdb_path = '" + duckdb_path + "'\n"
    )
    (ws / "factpull.toml").write_text(toml, encoding="utf-8")
    (ws / "sources" / file_name).write_text(content, encoding="utf-8")

    con = duckdb.connect(str(tmp_path / "template.duckdb"))
    try:
        for stmt in ddl:
            con.execute(stmt)
    finally:
        con.close()

    dmt, log_path = _write_fake_dmt(tmp_path)
    monkeypatch.setenv("FACTPULL_DMT", dmt)
    return str(ws), duckdb_path, log_path


def _unquote(value):
    value = value.strip()
    if len(value) >= 2 and value[0] == "'" and value[-1] == "'":
        return value[1:-1].replace("''", "'")
    if len(value) >= 2 and value[0] == '"' and value[-1] == '"':
        return value[1:-1]
    return value


def _entity_blocks(text):
    blocks = {}
    current = None
    for line in text.splitlines():
        if line.startswith("- name: "):
            current = _unquote(line[len("- name: "):])
            blocks[current] = []
        elif current is not None:
            if line and not line.startswith(" ") and not line.startswith("-"):
                current = None
                continue
            blocks[current].append(line)
    return blocks


def _provenance(duckdb_path):
    con = duckdb.connect(duckdb_path, read_only=True)
    try:
        return con.execute(
            "SELECT entity, entity_key, field, source_id, location, quote, confidence "
            "FROM main.factpull_provenance"
        ).fetchall()
    finally:
        con.close()


def test_ac_build_010_tree_tables_load_table_ingest_rows_and_provenance(tmp_path, monkeypatch, capsys):
    content = "{\"data\": [{\"id\": 7, \"customer\": \"Acme\", \"items\": [{\"sku\": \"A1\"}, {\"sku\": \"B2\"}]}]}"
    w, duckdb_path, _log = _make_workspace(
        tmp_path,
        monkeypatch,
        "orders.json",
        content,
        [
            "CREATE TABLE main.orders (id INTEGER, customer VARCHAR)",
            "CREATE TABLE main.orders_items (orders_items_id INTEGER, orders_id INTEGER, sku VARCHAR)",
        ],
    )

    rc = build_task.main(["build", "--workspace", w])
    out = capsys.readouterr().out

    assert rc == 0
    assert out.splitlines()[0] == "Read 2 table(s) from 1 source(s); skipped 0 source(s) of other kinds"

    model_text = (tmp_path / "ws" / "model" / "models" / "factpull.yml").read_text(encoding="utf-8")
    blocks = _entity_blocks(model_text)
    assert "orders" in blocks
    assert "orders_items" in blocks
    refs = []
    for line in blocks["orders_items"]:
        s = line.strip()
        if s.startswith("references:"):
            refs.append(_unquote(s[len("references:"):]))
    assert "ref('orders')" in refs

    con = duckdb.connect(duckdb_path, read_only=True)
    try:
        orders = con.execute("SELECT id, customer FROM main.orders ORDER BY id").fetchall()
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
    ) in prov


def test_ac_build_010_document_root_location_and_no_empty_pointer(tmp_path, monkeypatch, capsys):
    content = "{\"title\": \"x\", \"tags\": [\"a\", \"b\"]}"
    w, duckdb_path, _log = _make_workspace(
        tmp_path,
        monkeypatch,
        "three.json",
        content,
        [
            "CREATE TABLE main.three (three_id INTEGER, title VARCHAR)",
            "CREATE TABLE main.three_tags (three_tags_id INTEGER, three_id INTEGER, value VARCHAR)",
        ],
    )

    rc = build_task.main(["build", "--workspace", w])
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