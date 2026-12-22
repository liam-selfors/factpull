# hotdocs-criterion: sha256:018886ca11cbd0fd0edffba2b5d1ef2e85bb4540e45e81bb57858ac2c723586b
"""AC-BUILD-010: rows and provenance of tree tables (R-BUILD-002)."""

import os
import stat
import sys

import duckdb

import build_task


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def write_fake_dmt(tmp_path):
    log_path = str(tmp_path / "dmt.log")
    template = str(tmp_path / "template.duckdb")
    script = tmp_path / "fake_dmt"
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
        "    path = None",
        "    with open('profiles.yml', encoding='utf-8') as f:",
        "        for line in f:",
        "            s = line.strip()",
        "            if s.startswith('path:'):",
        "                path = s[len('path:'):].strip()",
        "                if len(path) >= 2 and path[0] == path[-1] and path[0] in ('\"', \"'\"):",
        "                    path = path[1:-1]",
        "                break",
        "    if path:",
        "        shutil.copyfile(TEMPLATE, path)",
        "if cmd == 'test':",
        "    print('Tests: 1 passed, 0 failed, 0 errored')",
        "sys.exit(0)",
        "",
    ]
    script.write_text("\n".join(lines), encoding="utf-8")
    script.chmod(script.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return str(script), log_path


def make_workspace(tmp_path, file_name, content, create_sql):
    w = tmp_path / "w"
    (w / "sources").mkdir(parents=True)
    (w / "sources" / file_name).write_text(content, encoding="utf-8")
    duckdb_path = str(tmp_path / "factpull.duckdb")
    toml = (
        "[model]\n"
        + "provider = \"none\"\n"
        + "\n"
        + "[output]\n"
        + "duckdb_path = " + repr(duckdb_path) + "\n"
    )
    (w / "factpull.toml").write_text(toml, encoding="utf-8")
    con = duckdb.connect(str(tmp_path / "template.duckdb"))
    try:
        for sql in create_sql:
            con.execute(sql)
    finally:
        con.close()
    return str(w), duckdb_path


def unquote(value):
    value = value.strip()
    if len(value) >= 2 and value[0] == "'" and value[-1] == "'":
        return value[1:-1].replace("''", "'")
    if len(value) >= 2 and value[0] == '"' and value[-1] == '"':
        return value[1:-1].replace('\\"', '"')
    return value


def entity_blocks(text):
    blocks = {}
    current = None
    for line in text.splitlines():
        if line.startswith("- name: "):
            current = unquote(line[len("- name: "):])
            blocks[current] = []
        elif current is not None:
            if line and not line.startswith(" ") and not line.startswith("-"):
                current = None
                continue
            blocks[current].append(line)
    return blocks


def test_nested_json_rows_and_pointer_provenance(tmp_path, monkeypatch, capsys):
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
    dmt, log_path = write_fake_dmt(tmp_path)
    monkeypatch.setenv("FACTPULL_DMT", dmt)

    code = build_task.main(["build", "--workspace", w])
    out = capsys.readouterr().out

    assert code == 0, out
    assert out.splitlines()[0] == "Read 2 table(s) from 1 source(s); skipped 0 source(s) of other kinds"

    model_text = open(os.path.join(w, "model", "models", "factpull.yml"), encoding="utf-8").read()
    blocks = entity_blocks(model_text)
    assert "orders" in blocks
    assert "orders_items" in blocks
    refs = []
    for line in blocks["orders_items"]:
        s = line.strip()
        if s.startswith("references:"):
            refs.append(unquote(s[len("references:"):]))
    assert "ref('orders')" in refs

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
        "orders_items",
        "2",
        "sku",
        "sources/orders.json",
        "pointer /data/0/items/1/sku",
        "B2",
        1.0,
    ) in prov


def test_document_root_location_for_generated_key(tmp_path, monkeypatch, capsys):
    content = "{\"title\": \"x\", \"tags\": [\"a\", \"b\"]}"
    # The flattener gives the child table three.tags its own generated key
    # column (three_tags_id) before the link column, so the stand-in for
    # dmt apply creates that column too; otherwise the load could not run.
    w, duckdb_path = make_workspace(
        tmp_path,
        "three.json",
        content,
        [
            "CREATE TABLE main.three (three_id INTEGER, title VARCHAR)",
            "CREATE TABLE main.three_tags (three_tags_id INTEGER, three_id INTEGER, value VARCHAR)",
        ],
    )
    dmt, log_path = write_fake_dmt(tmp_path)
    monkeypatch.setenv("FACTPULL_DMT", dmt)

    code = build_task.main(["build", "--workspace", w])
    out = capsys.readouterr().out

    assert code == 0, out

    con = duckdb.connect(duckdb_path, read_only=True)
    try:
        prov = con.execute(
            "SELECT entity, entity_key, field, location FROM main.factpull_provenance"
        ).fetchall()
    finally:
        con.close()

    assert ("three", "1", "three_id", "document root") in prov
    assert any(e == "three" and f == "title" and loc == "pointer /title" for e, k, f, loc in prov)
    assert not any(loc == "pointer " for e, k, f, loc in prov)