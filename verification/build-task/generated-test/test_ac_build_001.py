# hotdocs-criterion: sha256:e1f1ad2196424fbb4f063f3250906d27ae2d77abcf61403dffc3268d87d6fb2d
import json
import os
import stat
import sys

import duckdb

import build_task


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _write_fake_dmt(tmp_path, log_path, template_path):
    script = tmp_path / "fake_dmt.py"
    source = (
        "#!" + sys.executable + "\n"
        "import os\n"
        "import shutil\n"
        "import sys\n"
        "LOG = " + repr(str(log_path)) + "\n"
        "TEMPLATE = " + repr(str(template_path)) + "\n"
        "arg = sys.argv[1] if len(sys.argv) > 1 else ''\n"
        "with open(LOG, 'a', encoding='utf-8') as f:\n"
        "    f.write(arg + '\\n')\n"
        "if arg == 'apply' and os.path.exists(TEMPLATE):\n"
        "    path = None\n"
        "    if os.path.exists('profiles.yml'):\n"
        "        with open('profiles.yml', encoding='utf-8') as f:\n"
        "            for line in f:\n"
        "                s = line.strip()\n"
        "                if s.startswith('path:'):\n"
        "                    path = s[len('path:'):].strip()\n"
        "                    if len(path) >= 2 and path[0] == path[-1] and path[0] in ('\"', \"'\"):\n"
        "                        path = path[1:-1]\n"
        "                    break\n"
        "    if path:\n"
        "        shutil.copyfile(TEMPLATE, path)\n"
        "if arg == 'test':\n"
        "    print('Tests: 1 passed, 0 failed, 0 errored')\n"
        "sys.exit(0)\n"
    )
    script.write_text(source, encoding="utf-8")
    script.chmod(script.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return script


def _entity_blocks(text):
    blocks = {}
    current_name = None
    current_lines = []
    for line in text.splitlines():
        if line.startswith("- name: "):
            if current_name is not None:
                blocks[current_name] = "\n".join(current_lines)
            current_name = line[len("- name: "):].strip().strip("'\"")
            current_lines = [line]
        elif current_name is not None:
            if line and not line.startswith(" ") and not line.startswith("-"):
                blocks[current_name] = "\n".join(current_lines)
                current_name = None
                current_lines = []
            else:
                current_lines.append(line)
    if current_name is not None:
        blocks[current_name] = "\n".join(current_lines)
    return blocks


def test_ac_build_001_full_build_of_two_csv_tables(tmp_path, monkeypatch):
    w = tmp_path / "w"
    sources = w / "sources"
    sources.mkdir(parents=True)
    (sources / "customers.csv").write_text("customer_id,city\n1,Oslo\n2,Rome\n", encoding="utf-8")
    (sources / "orders.csv").write_text("order_id,customer_id\n10,1\n11,2\n", encoding="utf-8")
    (sources / "memo.md").write_text("# Memo\n\nSome notes.\n", encoding="utf-8")

    duckdb_path = tmp_path / "factpull.duckdb"
    toml = (
        "[model]\n"
        "provider = \"none\"\n"
        "\n"
        "[output]\n"
        "duckdb_path = " + repr(str(duckdb_path)) + "\n"
    )
    (w / "factpull.toml").write_text(toml, encoding="utf-8")

    template_path = tmp_path / "template.duckdb"
    con = duckdb.connect(str(template_path))
    try:
        con.execute("CREATE TABLE main.customers (customer_id INTEGER, city VARCHAR)")
        con.execute("CREATE TABLE main.orders (order_id INTEGER, customer_id INTEGER)")
        con.execute("CHECKPOINT")
    finally:
        con.close()

    log_path = tmp_path / "dmt.log"
    fake = _write_fake_dmt(tmp_path, log_path, template_path)
    monkeypatch.setenv("FACTPULL_DMT", str(fake))

    rc = build_task.main(["build", "--workspace", str(w)])
    assert rc == 0

    assert log_path.exists()
    logged = [line for line in log_path.read_text(encoding="utf-8").splitlines() if line != ""]
    assert logged == ["compile", "plan", "apply", "test"]

    model_file = w / "model" / "models" / "factpull.yml"
    assert model_file.is_file()
    text = model_file.read_text(encoding="utf-8")
    blocks = _entity_blocks(text)
    assert "customers" in blocks
    assert "orders" in blocks
    orders_block = blocks["orders"]
    assert "foreign_keys:" in orders_block
    assert ("ref('customers')" in orders_block) or ("ref(''customers'')" in orders_block)

    assert duckdb_path.exists()
    con = duckdb.connect(str(duckdb_path), read_only=True)
    try:
        customers = con.execute("SELECT count(*) FROM main.customers").fetchone()[0]
        orders = con.execute("SELECT count(*) FROM main.orders").fetchone()[0]
    finally:
        con.close()
    assert customers == 2
    assert orders == 2

    state_path = w / ".factpull" / "state.json"
    assert state_path.is_file()
    state = json.loads(state_path.read_text(encoding="utf-8"))
    assert isinstance(state, dict)
    assert sorted(state.keys()) == ["sources/customers.csv", "sources/memo.md", "sources/orders.csv"]