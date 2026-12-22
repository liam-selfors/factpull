# hotdocs-criterion: sha256:d9dad0b7425ec851241dcdde27e8537b6458ad6ed33eaf36e3148b35fa4e3b0a
import os
import stat
import sys

import duckdb

import build_task


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _write_fake_dmt(tmp_path, log_path, template_path):
    script = tmp_path / "fake_dmt"
    lines = [
        "#!" + sys.executable,
        "import os",
        "import shutil",
        "import sys",
        "LOG = " + repr(str(log_path)),
        "TEMPLATE = " + repr(str(template_path)),
        "cmd = sys.argv[1] if len(sys.argv) > 1 else ''",
        "with open(LOG, 'a', encoding='utf-8') as fh:",
        "    fh.write(cmd + '\\n')",
        "if cmd == 'apply' and os.path.exists(TEMPLATE):",
        "    target = None",
        "    with open('profiles.yml', encoding='utf-8') as fh:",
        "        for line in fh:",
        "            s = line.strip()",
        "            if s.startswith('path:'):",
        "                v = s[len('path:'):].strip()",
        "                if len(v) >= 2 and v[0] == v[-1] and v[0] in ('\"', \"'\"):",
        "                    v = v[1:-1]",
        "                target = v",
        "    if target:",
        "        shutil.copyfile(TEMPLATE, target)",
        "if cmd == 'test':",
        "    print('Tests: 1 passed, 0 failed, 0 errored')",
        "sys.exit(0)",
    ]
    script.write_text("\n".join(lines) + "\n", encoding="utf-8")
    script.chmod(script.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return script


def _entity_segments(text):
    lines = text.splitlines()
    starts = []
    for i, line in enumerate(lines):
        s = line.strip()
        if s.startswith("- name: ") and i + 1 < len(lines) and lines[i + 1].strip().startswith("schema:"):
            name = s[len("- name: "):].strip()
            if len(name) >= 2 and name[0] == name[-1] and name[0] in ("'", '"'):
                name = name[1:-1]
            starts.append((i, name))
    segments = {}
    for idx, (i, name) in enumerate(starts):
        end = starts[idx + 1][0] if idx + 1 < len(starts) else len(lines)
        segments[name] = "\n".join(lines[i:end])
    return [name for _, name in starts], segments


def test_ac_build_010_tree_source_rows_and_provenance(tmp_path, monkeypatch, capsys):
    workspace = tmp_path / "w"
    sources = workspace / "sources"
    sources.mkdir(parents=True)
    (sources / "orders.json").write_text(
        '{"data": [{"id": 7, "customer": "Acme", "items": [{"sku": "A1"}, {"sku": "B2"}]}]}',
        encoding="utf-8",
    )
    duckdb_path = tmp_path / "out.duckdb"
    toml = (
        "[model]\n"
        "provider = \"none\"\n"
        "\n"
        "[output]\n"
        "duckdb_path = " + '"' + str(duckdb_path).replace("\\", "\\\\") + '"' + "\n"
    )
    (workspace / "factpull.toml").write_text(toml, encoding="utf-8")

    template = tmp_path / "template.duckdb"
    con = duckdb.connect(str(template))
    try:
        con.execute("CREATE TABLE main.orders (id INTEGER, customer VARCHAR)")
        con.execute(
            "CREATE TABLE main.orders_items (orders_items_id INTEGER, orders_id INTEGER, sku VARCHAR)"
        )
    finally:
        con.close()

    log_path = tmp_path / "dmt.log"
    script = _write_fake_dmt(tmp_path, log_path, template)
    monkeypatch.setenv("FACTPULL_DMT", str(script))

    rc = build_task.main(["build", "--workspace", str(workspace)])
    out = capsys.readouterr().out

    assert rc == 0, out
    assert out.splitlines()[0] == (
        "Read 2 table(s) from 1 source(s); skipped 0 source(s) of other kinds"
    )

    model_text = (workspace / "model" / "models" / "factpull.yml").read_text(encoding="utf-8")
    names, segments = _entity_segments(model_text)
    assert "orders" in names
    assert "orders_items" in names
    items_seg = segments["orders_items"]
    assert "foreign_keys" in items_seg
    assert ("ref('orders')" in items_seg) or ("ref(''orders'')" in items_seg)

    con = duckdb.connect(str(duckdb_path), read_only=True)
    try:
        orders = con.execute("SELECT id, customer FROM main.orders").fetchall()
        items = con.execute(
            "SELECT orders_items_id, orders_id, sku FROM main.orders_items ORDER BY orders_items_id"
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
    ) in prov