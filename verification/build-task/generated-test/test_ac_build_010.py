# hotdocs-criterion: sha256:674884d7493d93a1569dfa6e4b465203468a04cdabb8251b875bdbf9b6413713
import json
import os
import stat
import sys

import duckdb

import build_task


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def make_fake_dmt(tmp_path):
    log = str(tmp_path / "dmt.log")
    template = str(tmp_path / "template.duckdb")
    script = tmp_path / "fake_dmt.py"
    src = (
        "#!" + sys.executable + "\n"
        "import os\n"
        "import shutil\n"
        "import sys\n"
        "LOG = " + repr(log) + "\n"
        "TEMPLATE = " + repr(template) + "\n"
        "cmd = sys.argv[1] if len(sys.argv) > 1 else ''\n"
        "with open(LOG, 'a', encoding='utf-8') as f:\n"
        "    f.write(cmd + '\\n')\n"
        "if cmd == 'apply' and os.path.exists(TEMPLATE):\n"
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
        "if cmd == 'test':\n"
        "    print('Tests: 1 passed, 0 failed, 0 errored')\n"
        "sys.exit(0)\n"
    )
    script.write_text(src, encoding="utf-8")
    script.chmod(script.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return str(script)


def make_workspace(tmp_path, name, content, ddl):
    w = tmp_path / "w"
    (w / "sources").mkdir(parents=True)
    (w / "sources" / name).write_text(content, encoding="utf-8")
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
    con = duckdb.connect(str(tmp_path / "template.duckdb"))
    try:
        for stmt in ddl:
            con.execute(stmt)
    finally:
        con.close()
    return str(w), duckdb_path


def entity_sections(text):
    sections = {}
    current = None
    for line in text.splitlines():
        if line.startswith("- name: "):
            current = line[len("- name: "):].strip().strip("'\"")
            sections[current] = []
        elif current is not None and line and not line.startswith(" ") and not line.startswith("-"):
            current = None
        elif current is not None:
            sections[current].append(line)
    return {k: "\n".join(v) for k, v in sections.items()}


def test_tree_tables_rows_and_provenance_from_table_ingest(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("FACTPULL_DMT", make_fake_dmt(tmp_path))
    content = "{\"data\": [{\"id\": 7, \"customer\": \"Acme\", \"items\": [{\"sku\": \"A1\"}, {\"sku\": \"B2\"}]}]}"
    w, duckdb_path = make_workspace(
        tmp_path,
        "orders.json",
        content,
        [
            "CREATE TABLE main.orders (id INTEGER, customer VARCHAR)",
            "CREATE TABLE main.orders_items (orders_items_id INTEGER, orders_id INTEGER, sku VARCHAR)",
        ],
    )

    rc = build_task.main(["build", "--workspace", w])
    out = capsys.readouterr()
    assert rc == 0, out.err
    assert out.out.splitlines()[0] == "Read 2 table(s) from 1 source(s); skipped 0 source(s) of other kinds"

    yml = os.path.join(w, "model", "models", "factpull.yml")
    text = open(yml, encoding="utf-8").read()
    sections = entity_sections(text)
    assert "orders" in sections
    assert "orders_items" in sections
    assert "foreign_keys:" in sections["orders_items"]
    assert "ref('orders')" in sections["orders_items"]

    con = duckdb.connect(duckdb_path, read_only=True)
    try:
        orders = con.execute("SELECT id, customer FROM main.orders").fetchall()
        items = con.execute(
            "SELECT orders_items_id, orders_id, sku FROM main.orders_items ORDER BY orders_items_id"
        ).fetchall()
        prov = con.execute(
            "SELECT entity, entity_key, field, source_id, location, quote, confidence "
            "FROM main.factpull_provenance"
        ).fetchall()
    finally:
        con.close()

    assert orders == [(7, "Acme")]
    assert items == [(1, 7, "A1"), (2, 7, "B2")]
    assert (
        "orders_items", "2", "sku", "sources/orders.json",
        "pointer /data/0/items/1/sku", "B2", 1.0,
    ) in prov


def test_root_table_surrogate_key_provenance_is_document_root(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("FACTPULL_DMT", make_fake_dmt(tmp_path))
    content = "{\"title\": \"x\", \"tags\": [\"a\", \"b\"]}"
    w, duckdb_path = make_workspace(
        tmp_path,
        "three.json",
        content,
        [
            "CREATE TABLE main.three (three_id INTEGER, title VARCHAR)",
            "CREATE TABLE main.three_tags (three_tags_id INTEGER, three_id INTEGER, value VARCHAR)",
        ],
    )

    rc = build_task.main(["build", "--workspace", w])
    out = capsys.readouterr()
    assert rc == 0, out.err

    con = duckdb.connect(duckdb_path, read_only=True)
    try:
        prov = con.execute(
            "SELECT entity, entity_key, field, location FROM main.factpull_provenance"
        ).fetchall()
    finally:
        con.close()

    assert any(
        r[0] == "three" and r[1] == "1" and r[2] == "three_id" and r[3] == "document root"
        for r in prov
    ), prov
    assert any(
        r[0] == "three" and r[2] == "title" and r[3] == "pointer /title"
        for r in prov
    ), prov
    assert not any(r[3] == "pointer " for r in prov), prov