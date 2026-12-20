# hotdocs-criterion: sha256:749651fc5d3090aa06942eba1199e3a41814861c5e7372f492dabd3147b35a68
import os
import re
import stat

import duckdb

import build_task


ORDERS_JSON = (
    "{\"data\": [{\"id\": 7, \"customer\": \"Acme\", "
    "\"items\": [{\"sku\": \"A1\"}, {\"sku\": \"B2\"}]}]}"
)


def _make_fake_dmt(tmp_path):
    log_path = tmp_path / "dmt.log"
    script = tmp_path / "fake_dmt"
    text = (
        "#!/bin/sh\n"
        + "echo \"$1\" >> " + repr(str(log_path)) + "\n"
        + "if [ \"$1\" = \"test\" ]; then\n"
        + "  echo 'Tests: 1 passed, 0 failed, 0 errored'\n"
        + "fi\n"
        + "exit 0\n"
    )
    script.write_text(text, encoding="utf-8")
    script.chmod(script.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return script, log_path


def _entity_sections(yml_text):
    pattern = re.compile(r"(?m)^([ \t]*)- name: ([^\n]+)\n\1  schema:")
    matches = list(pattern.finditer(yml_text))
    sections = {}
    for i, m in enumerate(matches):
        end = matches[i + 1].start() if i + 1 < len(matches) else len(yml_text)
        name = m.group(2).strip().strip("'\"")
        sections[name] = yml_text[m.start():end]
    return sections


def test_ac_build_010_tree_source_rows_and_pointer_provenance(tmp_path, monkeypatch, capsys):
    workspace = tmp_path / "w"
    sources = workspace / "sources"
    sources.mkdir(parents=True)
    (sources / "orders.json").write_text(ORDERS_JSON, encoding="utf-8")

    db_path = tmp_path / "out.duckdb"
    toml_text = "[output]\n" + "duckdb_path = " + repr(str(db_path)) + "\n"
    (workspace / "factpull.toml").write_text(toml_text, encoding="utf-8")

    script, log_path = _make_fake_dmt(tmp_path)
    monkeypatch.setenv("FACTPULL_DMT", str(script))

    con = duckdb.connect(str(db_path))
    try:
        con.execute("CREATE TABLE main.orders (id INTEGER, customer VARCHAR)")
        con.execute(
            "CREATE TABLE main.orders_items "
            "(orders_items_id INTEGER, orders_id INTEGER, sku VARCHAR)"
        )
    finally:
        con.close()

    rc = build_task.main(["build", "--workspace", str(workspace)])
    captured = capsys.readouterr()

    assert rc == 0, captured.err
    lines = captured.out.splitlines()
    assert lines, captured.out
    assert lines[0] == "Read 2 table(s) from 1 source(s); skipped 0 source(s) of other kinds"

    yml_path = workspace / "model" / "models" / "factpull.yml"
    assert yml_path.is_file()
    yml_text = yml_path.read_text(encoding="utf-8")
    sections = _entity_sections(yml_text)
    assert "orders" in sections, yml_text
    assert "orders_items" in sections, yml_text
    items_section = sections["orders_items"]
    assert "foreign_keys" in items_section, yml_text
    assert ("ref('orders')" in items_section) or ("ref(''orders'')" in items_section), yml_text

    con = duckdb.connect(str(db_path))
    try:
        orders = con.execute("SELECT id, customer FROM main.orders").fetchall()
        items = con.execute(
            "SELECT orders_items_id, orders_id, sku FROM main.orders_items "
            "ORDER BY orders_items_id"
        ).fetchall()
        prov = con.execute(
            "SELECT entity, entity_key, field, source_id, location, quote, confidence "
            "FROM main.factpull_provenance "
            "WHERE entity = 'orders_items' AND entity_key = '2' AND field = 'sku'"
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
    ) in prov, prov