# hotdocs-criterion: sha256:9eef08034286a9298c372ccb2b063d6c61f61fe621bb0fad0785e3a10e33d2d2
import os
import stat
import sys
from pathlib import Path

import duckdb

import build_task


ORDERS_JSON = "{\"data\": [{\"id\": 7, \"customer\": \"Acme\", \"items\": [{\"sku\": \"A1\"}, {\"sku\": \"B2\"}]}]}"


def _tool_root():
    gen = next(p for p in Path(build_task.__file__).resolve().parents if p.name == "gen")
    return str(gen.parent)


def _write_fake_dmt(tmp_path):
    log_path = str(tmp_path / "dmt.log")
    template = str(tmp_path / "template.duckdb")
    script = tmp_path / "fake_dmt"
    src = (
        "#!" + sys.executable + "\n"
        "import os\n"
        "import shutil\n"
        "import sys\n"
        "log_path = " + repr(log_path) + "\n"
        "template = " + repr(template) + "\n"
        "cmd = sys.argv[1] if len(sys.argv) > 1 else ''\n"
        "with open(log_path, 'a', encoding='utf-8') as f:\n"
        "    f.write(cmd + '\\n')\n"
        "if cmd == 'apply' and os.path.exists(template):\n"
        "    target = None\n"
        "    with open('profiles.yml', encoding='utf-8') as f:\n"
        "        for line in f:\n"
        "            s = line.strip()\n"
        "            if s.startswith('path:'):\n"
        "                target = s[len('path:'):].strip()\n"
        "                if len(target) >= 2 and target[0] == target[-1] and target[0] in ('\"', \"'\"):\n"
        "                    target = target[1:-1]\n"
        "    if target:\n"
        "        shutil.copyfile(template, target)\n"
        "if cmd == 'test':\n"
        "    print('Tests: 1 passed, 0 failed, 0 errored')\n"
        "sys.exit(0)\n"
    )
    script.write_text(src, encoding="utf-8")
    os.chmod(str(script), os.stat(str(script)).st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return str(script), log_path


def _make_template(tmp_path):
    con = duckdb.connect(str(tmp_path / "template.duckdb"))
    try:
        con.execute("CREATE TABLE main.orders (id INTEGER, customer VARCHAR)")
        con.execute(
            "CREATE TABLE main.orders_items (orders_items_id INTEGER, orders_id INTEGER, sku VARCHAR)"
        )
    finally:
        con.close()


def _entity_blocks(text):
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
            lines.append(line)
    if current is not None:
        blocks[current] = "\n".join(lines)
    return blocks


def test_ac_build_010_json_tree_rows_and_provenance(tmp_path, monkeypatch, capsys):
    workspace = tmp_path / "w"
    (workspace / "sources").mkdir(parents=True)
    (workspace / "sources" / "orders.json").write_text(ORDERS_JSON, encoding="utf-8")
    db_path = str(tmp_path / "factpull.duckdb")
    toml = (
        "[model]\n"
        "provider = " + repr("none") + "\n"
        "\n"
        "[output]\n"
        "duckdb_path = " + repr(db_path) + "\n"
    )
    (workspace / "factpull.toml").write_text(toml, encoding="utf-8")

    dmt, log_path = _write_fake_dmt(tmp_path)
    _make_template(tmp_path)
    monkeypatch.setenv("FACTPULL_DMT", dmt)

    code = build_task.main(["build", "--workspace", str(workspace)], repo_root=_tool_root())
    out = capsys.readouterr()

    assert code == 0, out.out + "\n" + out.err
    first_line = out.out.splitlines()[0]
    assert first_line == "Read 2 table(s) from 1 source(s); skipped 0 source(s) of other kinds"

    model_text = (workspace / "model" / "models" / "factpull.yml").read_text(encoding="utf-8")
    blocks = _entity_blocks(model_text)
    assert "orders" in blocks, model_text
    assert "orders_items" in blocks, model_text
    items_block = blocks["orders_items"]
    assert "foreign_keys:" in items_block, model_text
    assert ("ref('orders')" in items_block) or ("ref(''orders'')" in items_block), model_text

    con = duckdb.connect(db_path, read_only=True)
    try:
        orders = con.execute("SELECT id, customer FROM main.orders").fetchall()
        assert orders == [(7, "Acme")]
        items = sorted(
            con.execute("SELECT orders_items_id, orders_id, sku FROM main.orders_items").fetchall()
        )
        assert items == [(1, 7, "A1"), (2, 7, "B2")]
        prov = con.execute(
            "SELECT entity, entity_key, field, source_id, location, quote, confidence "
            "FROM main.factpull_provenance "
            "WHERE entity = 'orders_items' AND entity_key = '2' AND field = 'sku'"
        ).fetchall()
    finally:
        con.close()

    assert (
        "orders_items",
        "2",
        "sku",
        "sources/orders.json",
        "pointer /data/0/items/1/sku",
        "B2",
        1.0,
    ) in prov, prov