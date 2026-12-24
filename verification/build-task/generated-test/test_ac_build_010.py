# hotdocs-criterion: sha256:81eacea974b1e81143706fdc9d47dd92a4d6649f55d402a502c337ae272b82b0
import json
import os
import stat
import sys

import duckdb

import build_task


ORDERS_JSON = (
    '{"data": [{"id": 7, "customer": "Acme", "items": '
    '[{"sku": "A1"}, {"sku": "B2"}]}]}'
)
THREE_JSON = '{"title": "x", "tags": ["a", "b"]}'


def write_fake_dmt(tmp_path):
    log = str(tmp_path / "dmt.log")
    template = str(tmp_path / "template.duckdb")
    script = (
        "#!" + sys.executable + "\n"
        "import os\n"
        "import shutil\n"
        "import sys\n"
        "arg = sys.argv[1] if len(sys.argv) > 1 else ''\n"
        "with open(" + repr(log) + ", 'a', encoding='utf-8') as f:\n"
        "    f.write(arg + '\\n')\n"
        "template = " + repr(template) + "\n"
        "if arg == 'apply' and os.path.exists(template):\n"
        "    path = None\n"
        "    with open('profiles.yml', encoding='utf-8') as f:\n"
        "        for line in f:\n"
        "            s = line.strip()\n"
        "            if s.startswith('path:'):\n"
        "                path = s[len('path:'):].strip()\n"
        "                if len(path) >= 2 and path[0] == path[-1] and path[0] in '\"\\'':\n"
        "                    path = path[1:-1]\n"
        "    if path:\n"
        "        shutil.copyfile(template, path)\n"
        "if arg == 'test':\n"
        "    print('Tests: 1 passed, 0 failed, 0 errored')\n"
        "sys.exit(0)\n"
    )
    dmt = tmp_path / "fake_dmt"
    dmt.write_text(script, encoding="utf-8")
    os.chmod(str(dmt), os.stat(str(dmt)).st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return str(dmt), log


def make_workspace(tmp_path, file_name, content):
    w = tmp_path / "w"
    (w / "sources").mkdir(parents=True)
    (w / "sources" / file_name).write_text(content, encoding="utf-8")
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
    return str(w), duckdb_path


def make_template(tmp_path, statements):
    con = duckdb.connect(str(tmp_path / "template.duckdb"))
    try:
        for s in statements:
            con.execute(s)
    finally:
        con.close()


def empty_repo_root(tmp_path):
    r = tmp_path / "repo"
    r.mkdir()
    return str(r)


def entity_blocks(text):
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
            if line and not line.startswith(" ") and not line.startswith("-"):
                blocks[current] = "\n".join(lines)
                current = None
                lines = []
            else:
                lines.append(line)
    if current is not None:
        blocks[current] = "\n".join(lines)
    return blocks


def provenance_rows(duckdb_path):
    con = duckdb.connect(duckdb_path, read_only=True)
    try:
        return con.execute(
            "SELECT entity, entity_key, field, source_id, location, quote, confidence "
            "FROM main.factpull_provenance"
        ).fetchall()
    finally:
        con.close()


def test_orders_tree_tables_rows_model_and_provenance(tmp_path, monkeypatch, capsys):
    dmt, _log = write_fake_dmt(tmp_path)
    monkeypatch.setenv("FACTPULL_DMT", dmt)
    w, duckdb_path = make_workspace(tmp_path, "orders.json", ORDERS_JSON)
    make_template(tmp_path, [
        "CREATE TABLE main.orders (id INTEGER, customer VARCHAR)",
        "CREATE TABLE main.orders_items (orders_items_id INTEGER, orders_id INTEGER, sku VARCHAR)",
    ])

    rc = build_task.main(["build", "--workspace", w], repo_root=empty_repo_root(tmp_path))
    out = capsys.readouterr().out

    assert rc == 0
    assert out.splitlines()[0] == "Read 2 table(s) from 1 source(s); skipped 0 source(s) of other kinds"

    yml_path = os.path.join(w, "model", "models", "factpull.yml")
    with open(yml_path, encoding="utf-8") as f:
        text = f.read()
    blocks = entity_blocks(text)
    assert "orders" in blocks
    assert "orders_items" in blocks
    items_block = blocks["orders_items"]
    assert "foreign_keys:" in items_block
    ref_lines = [ln for ln in items_block.splitlines() if ln.strip().startswith("references:")]
    assert any(
        ("ref('orders')" in ln) or ("ref(''orders'')" in ln) for ln in ref_lines
    ), items_block

    con = duckdb.connect(duckdb_path, read_only=True)
    try:
        orders = con.execute("SELECT id, customer FROM main.orders").fetchall()
        items = sorted(con.execute(
            "SELECT orders_items_id, orders_id, sku FROM main.orders_items"
        ).fetchall())
    finally:
        con.close()
    assert orders == [(7, "Acme")]
    assert items == [(1, 7, "A1"), (2, 7, "B2")]

    rows = provenance_rows(duckdb_path)
    assert (
        "orders_items", "2", "sku", "sources/orders.json",
        "pointer /data/0/items/1/sku", "B2", 1.0,
    ) in rows


def test_root_pointer_is_document_root(tmp_path, monkeypatch, capsys):
    dmt, _log = write_fake_dmt(tmp_path)
    monkeypatch.setenv("FACTPULL_DMT", dmt)
    w, duckdb_path = make_workspace(tmp_path, "three.json", THREE_JSON)
    make_template(tmp_path, [
        "CREATE TABLE main.three (three_id INTEGER, title VARCHAR)",
        "CREATE TABLE main.three_tags (three_tags_id INTEGER, three_id INTEGER, value VARCHAR)",
    ])

    rc = build_task.main(["build", "--workspace", w], repo_root=empty_repo_root(tmp_path))
    capsys.readouterr()

    assert rc == 0
    rows = provenance_rows(duckdb_path)
    assert any(
        r[0] == "three" and r[1] == "1" and r[2] == "three_id" and r[4] == "document root"
        for r in rows
    ), rows
    assert any(
        r[0] == "three" and r[2] == "title" and r[4] == "pointer /title"
        for r in rows
    ), rows
    assert not any(r[4] == "pointer " for r in rows), rows