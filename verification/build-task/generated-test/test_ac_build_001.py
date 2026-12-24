# hotdocs-criterion: sha256:20211fb01d6d6e0d64bd7026ddf4a4f2d985cb8daeb5fbeac139cf6ab5056f44
import json
import os
import stat
import sys

import duckdb

import build_task


def _write_fake_dmt(tmp_path, log_path, template_path):
    script = tmp_path / "fake_dmt.py"
    lines = [
        "#!" + sys.executable + "\n",
        "import os\n",
        "import shutil\n",
        "import sys\n",
        "LOG = " + repr(str(log_path)) + "\n",
        "TEMPLATE = " + repr(str(template_path)) + "\n",
        "arg = sys.argv[1] if len(sys.argv) > 1 else ''\n",
        "with open(LOG, 'a', encoding='utf-8') as f:\n",
        "    f.write(arg + '\\n')\n",
        "if arg == 'apply' and os.path.exists(TEMPLATE):\n",
        "    path = None\n",
        "    with open('profiles.yml', encoding='utf-8') as f:\n",
        "        for line in f:\n",
        "            s = line.strip()\n",
        "            if s.startswith('path:'):\n",
        "                v = s[len('path:'):].strip()\n",
        "                if len(v) >= 2 and v[0] == v[-1] and v[0] in (\"'\", '\"'):\n",
        "                    v = v[1:-1]\n",
        "                path = v\n",
        "    if path:\n",
        "        shutil.copyfile(TEMPLATE, path)\n",
        "if arg == 'test':\n",
        "    print('Tests: 1 passed, 0 failed, 0 errored')\n",
        "sys.exit(0)\n",
    ]
    script.write_text("".join(lines), encoding="utf-8")
    script.chmod(script.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return script


def _yaml_scalar(text):
    v = text.strip()
    if len(v) >= 2 and v[0] == "'" and v[-1] == "'":
        return v[1:-1].replace("''", "'")
    if len(v) >= 2 and v[0] == '"' and v[-1] == '"':
        return v[1:-1]
    return v


def _entity_blocks(text):
    blocks = {}
    current = None
    for line in text.splitlines():
        if line.startswith("- name:"):
            current = _yaml_scalar(line[len("- name:"):])
            blocks[current] = []
        elif current is not None:
            if line and not line.startswith(" ") and not line.startswith("-"):
                current = None
            else:
                blocks[current].append(line)
    return blocks


def test_build_tables_only_workspace(tmp_path, monkeypatch):
    w = tmp_path / "ws"
    sources = w / "sources"
    sources.mkdir(parents=True)
    (sources / "customers.csv").write_text("customer_id,city\n1,Oslo\n2,Rome\n", encoding="utf-8")
    (sources / "orders.csv").write_text("order_id,customer_id\n10,1\n11,2\n", encoding="utf-8")
    (sources / "memo.md").write_text("# Memo\n\nSome notes.\n", encoding="utf-8")

    duckdb_path = tmp_path / "factpull.duckdb"
    toml = (
        "[sources]\n"
        "paths = [\"sources\"]\n"
        "\n"
        "[model]\n"
        "provider = \"none\"\n"
        "\n"
        "[output]\n"
        "duckdb_path = " + json.dumps(str(duckdb_path)) + "\n"
    )
    (w / "factpull.toml").write_text(toml, encoding="utf-8")

    template = tmp_path / "template.duckdb"
    con = duckdb.connect(str(template))
    try:
        con.execute("CREATE TABLE main.customers (customer_id INTEGER, city VARCHAR)")
        con.execute("CREATE TABLE main.orders (order_id INTEGER, customer_id INTEGER)")
    finally:
        con.close()

    log_path = tmp_path / "dmt.log"
    script = _write_fake_dmt(tmp_path, log_path, template)
    monkeypatch.setenv("FACTPULL_DMT", str(script))

    rc = build_task.main(["build", "--workspace", str(w)])
    assert rc == 0

    logged = log_path.read_text(encoding="utf-8").splitlines()
    assert logged == ["compile", "plan", "apply", "test"]

    model_file = w / "model" / "models" / "factpull.yml"
    assert model_file.is_file()
    blocks = _entity_blocks(model_file.read_text(encoding="utf-8"))
    assert "customers" in blocks
    assert "orders" in blocks
    refs = []
    for line in blocks["orders"]:
        s = line.strip()
        if s.startswith("- "):
            s = s[2:].strip()
        if s.startswith("references:"):
            refs.append(_yaml_scalar(s[len("references:"):]))
    assert "ref('customers')" in refs

    assert duckdb_path.is_file()
    con = duckdb.connect(str(duckdb_path), read_only=True)
    try:
        assert con.execute("SELECT count(*) FROM main.customers").fetchone()[0] == 2
        assert con.execute("SELECT count(*) FROM main.orders").fetchone()[0] == 2
    finally:
        con.close()

    state = json.loads((w / ".factpull" / "state.json").read_text(encoding="utf-8"))
    assert set(state.keys()) == {
        "sources/customers.csv",
        "sources/memo.md",
        "sources/orders.csv",
    }