# hotdocs-criterion: sha256:06a811cc7f6fae57b7f8ebbc15efa79cbb064a1480cab801003aa02b8e5b0238
import json
import os
import stat
import sys

import duckdb

import build_task


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _unquote(text):
    v = text.strip()
    if len(v) >= 2 and v[0] == "'" and v[-1] == "'":
        return v[1:-1].replace("''", "'")
    if len(v) >= 2 and v[0] == '"' and v[-1] == '"':
        return json.loads(v)
    return v


def _entity_blocks(text):
    lines = text.splitlines()
    starts = []
    for i, line in enumerate(lines):
        stripped = line.lstrip(" ")
        if stripped.startswith("- name: "):
            starts.append((i, len(line) - len(stripped)))
    assert starts, "no entities found in model document"
    top = min(indent for _, indent in starts)
    entity_starts = [i for i, indent in starts if indent == top]
    blocks = {}
    for n, i in enumerate(entity_starts):
        end = entity_starts[n + 1] if n + 1 < len(entity_starts) else len(lines)
        block = lines[i:end]
        name = _unquote(lines[i].lstrip(" ")[len("- name: "):])
        blocks[name] = block
    return blocks


def _make_workspace(tmp_path):
    w = tmp_path / "ws"
    (w / "sources").mkdir(parents=True)
    duckdb_path = str(tmp_path / "out.duckdb")
    toml = (
        "[sources]\n"
        + "paths = [" + json.dumps("sources") + "]\n"
        + "\n[model]\n"
        + "provider = " + json.dumps("none") + "\n"
        + "\n[output]\n"
        + "target = " + json.dumps("duckdb") + "\n"
        + "duckdb_path = " + json.dumps(duckdb_path) + "\n"
    )
    (w / "factpull.toml").write_text(toml, encoding="utf-8")
    content = '{"data": [{"id": 7, "customer": "Acme", "items": [{"sku": "A1"}, {"sku": "B2"}]}]}'
    (w / "sources" / "orders.json").write_text(content, encoding="utf-8")
    return w, duckdb_path


def _make_fake_dmt(tmp_path):
    log_path = str(tmp_path / "dmt.log")
    script_path = tmp_path / "fake_dmt.py"
    src = (
        "#!" + sys.executable + "\n"
        + "import sys\n"
        + "arg = sys.argv[1] if len(sys.argv) > 1 else ''\n"
        + "with open(" + repr(log_path) + ", 'a', encoding='utf-8') as fh:\n"
        + "    fh.write(arg + '\\n')\n"
        + "if arg == 'test':\n"
        + "    print(" + repr("Tests: 1 passed, 0 failed, 0 errored") + ")\n"
        + "sys.exit(0)\n"
    )
    script_path.write_text(src, encoding="utf-8")
    os.chmod(str(script_path), os.stat(str(script_path)).st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return str(script_path), log_path


def test_ac_build_010_tree_source_rows_and_pointer_provenance(tmp_path, monkeypatch, capsys):
    w, duckdb_path = _make_workspace(tmp_path)
    dmt_path, log_path = _make_fake_dmt(tmp_path)
    monkeypatch.setenv(build_task.DMT_ENV, dmt_path)

    con = duckdb.connect(duckdb_path)
    try:
        con.execute("CREATE TABLE main.orders (id INTEGER, customer VARCHAR)")
        con.execute(
            "CREATE TABLE main.orders_items (orders_items_id INTEGER, orders_id INTEGER, sku VARCHAR)"
        )
    finally:
        con.close()

    rc = build_task.main(["build", "--workspace", str(w)])
    captured = capsys.readouterr()

    assert rc == 0, captured.err
    out_lines = captured.out.splitlines()
    assert out_lines, "no stdout"
    assert out_lines[0] == "Read 2 table(s) from 1 source(s); skipped 0 source(s) of other kinds"

    model_path = w / "model" / "models" / "factpull.yml"
    assert model_path.is_file()
    text = model_path.read_text(encoding="utf-8")
    blocks = _entity_blocks(text)
    assert set(blocks) == {"orders", "orders_items"}

    items_block = blocks["orders_items"]
    references = [
        _unquote(line.split("references:", 1)[1])
        for line in items_block
        if line.strip().startswith("references:") or line.strip().startswith("- references:")
    ]
    assert "ref('orders')" in references, "\n".join(items_block)
    orders_refs = [
        line for line in blocks["orders"]
        if "references:" in line
    ]
    assert orders_refs == []

    con = duckdb.connect(duckdb_path)
    try:
        orders = con.execute("SELECT id, customer FROM main.orders ORDER BY id").fetchall()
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

    expected = (
        "orders_items",
        "2",
        "sku",
        "sources/orders.json",
        "pointer /data/0/items/1/sku",
        "B2",
        1.0,
    )
    matching = [r for r in prov if tuple(r[:6]) == expected[:6]]
    assert matching, prov
    assert any(float(r[6]) == 1.0 for r in matching)

    with open(log_path, encoding="utf-8") as fh:
        calls = [line.strip() for line in fh if line.strip()]
    assert "test" in calls