# hotdocs-criterion: sha256:481aeac225be8d06d5b4370042d3bb561973807ae6398cdaf4d41169e9a53158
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
    lines = [
        "#!" + sys.executable + "\n",
        "import os\n",
        "import shutil\n",
        "import sys\n",
        "LOG = " + repr(str(log_path)) + "\n",
        "TEMPLATE = " + repr(str(template_path)) + "\n",
        "cmd = sys.argv[1] if len(sys.argv) > 1 else ''\n",
        "with open(LOG, 'a', encoding='utf-8') as f:\n",
        "    f.write(cmd + '\\n')\n",
        "if cmd == 'apply' and os.path.exists(TEMPLATE):\n",
        "    path = None\n",
        "    with open('profiles.yml', encoding='utf-8') as f:\n",
        "        for line in f:\n",
        "            s = line.strip()\n",
        "            if s.startswith('path:'):\n",
        "                path = s[len('path:'):].strip()\n",
        "                if len(path) >= 2 and path[0] == path[-1] and path[0] in (\"'\", '\"'):\n",
        "                    path = path[1:-1]\n",
        "    if path:\n",
        "        shutil.copyfile(TEMPLATE, path)\n",
        "if cmd == 'test':\n",
        "    print('Tests: 1 passed, 0 failed, 0 errored')\n",
        "sys.exit(0)\n",
    ]
    script.write_text("".join(lines), encoding="utf-8")
    script.chmod(script.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return script


def _entity_blocks(text):
    lines = text.splitlines()
    indents = [len(l) - len(l.lstrip(" ")) for l in lines if l.lstrip(" ").startswith("- name: ")]
    assert indents, text
    top = min(indents)
    blocks = {}
    current = None
    for line in lines:
        indent = len(line) - len(line.lstrip(" "))
        stripped = line.strip()
        if indent == top and stripped.startswith("- name: "):
            name = stripped[len("- name: "):].strip().strip("'\"")
            current = name
            blocks[current] = []
            continue
        if current is not None:
            if indent <= top and stripped and not stripped.startswith("- "):
                if indent < top or not line.startswith(" " * (top + 1)):
                    # a key at entity-list level or above ends the block
                    if indent < top or stripped.endswith(":"):
                        current = None
                        continue
            blocks[current].append(line)
    return blocks


def test_build_runs_dmt_and_loads_tables(tmp_path, monkeypatch):
    w = tmp_path / "ws"
    sources = w / "sources"
    sources.mkdir(parents=True)
    (sources / "customers.csv").write_text("customer_id,name\n1,Ada\n2,Bob\n", encoding="utf-8")
    (sources / "orders.csv").write_text("order_id,customer_id\n10,1\n11,2\n", encoding="utf-8")
    (sources / "memo.md").write_text("# Memo\n\nNothing much.\n", encoding="utf-8")

    db_path = tmp_path / "factpull.duckdb"
    toml = (
        "[model]\n"
        "provider = \"none\"\n"
        "\n"
        "[output]\n"
        "duckdb_path = " + repr(str(db_path)) + "\n"
    )
    (w / "factpull.toml").write_text(toml, encoding="utf-8")

    template = tmp_path / "template.duckdb"
    con = duckdb.connect(str(template))
    con.execute("CREATE TABLE main.customers (customer_id INTEGER, name VARCHAR)")
    con.execute("CREATE TABLE main.orders (order_id INTEGER, customer_id INTEGER)")
    con.close()

    log_path = tmp_path / "dmt.log"
    script = _write_fake_dmt(tmp_path, log_path, template)
    monkeypatch.setenv("FACTPULL_DMT", str(script))

    rc = build_task.main(["build", "--workspace", str(w)])
    assert rc == 0

    logged = [l for l in log_path.read_text(encoding="utf-8").splitlines() if l.strip()]
    assert logged == ["compile", "plan", "apply", "test"]

    model_file = w / "model" / "models" / "factpull.yml"
    assert model_file.is_file()
    text = model_file.read_text(encoding="utf-8")
    blocks = _entity_blocks(text)
    assert "customers" in blocks, text
    assert "orders" in blocks, text
    orders_text = "\n".join(blocks["orders"])
    assert "foreign_keys:" in orders_text, text
    refs = []
    for line in blocks["orders"]:
        s = line.strip()
        if s.startswith("- "):
            s = s[2:].strip()
        if s.startswith("references:"):
            value = s[len("references:"):].strip()
            refs.append(value.replace("'", "").replace('"', ""))
    assert "ref(customers)" in refs, text

    con = duckdb.connect(str(db_path), read_only=True)
    try:
        assert con.execute("SELECT count(*) FROM main.customers").fetchone()[0] == 2
        assert con.execute("SELECT count(*) FROM main.orders").fetchone()[0] == 2
    finally:
        con.close()

    state = json.loads((w / ".factpull" / "state.json").read_text(encoding="utf-8"))
    for key in ("sources/customers.csv", "sources/memo.md", "sources/orders.csv"):
        assert key in state