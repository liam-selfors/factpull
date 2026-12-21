# hotdocs-criterion: sha256:1fbf5c9b5367c8f9c9cd0fca494c623ee73ae0d63f3f7ca8223038fdc3961fdc
import json
import os
import re
import stat
import sys

import duckdb

import build_task


def _write_fake_dmt(tmp_path, log_path, template_path):
    script = tmp_path / "fake_dmt.py"
    src = (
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
        "    target = None\n"
        "    with open('profiles.yml', encoding='utf-8') as f:\n"
        "        for line in f:\n"
        "            s = line.strip()\n"
        "            if s.startswith('path:'):\n"
        "                v = s[len('path:'):].strip()\n"
        "                if len(v) >= 2 and v[0] == v[-1] and v[0] in ('\"', \"'\"):\n"
        "                    v = v[1:-1]\n"
        "                target = v\n"
        "    if target:\n"
        "        shutil.copyfile(TEMPLATE, target)\n"
        "if arg == 'test':\n"
        "    print('Tests: 1 passed, 0 failed, 0 errored')\n"
        "sys.exit(0)\n"
    )
    script.write_text(src, encoding="utf-8")
    script.chmod(script.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return script


def _entity_blocks(text):
    lines = text.splitlines()
    pattern = re.compile(r"^(\s*)- name: (.+?)\s*$")
    matches = []
    for i, line in enumerate(lines):
        m = pattern.match(line)
        if m:
            matches.append((i, len(m.group(1)), m.group(2).strip().strip("'\"")))
    assert matches, text
    top = min(indent for _, indent, _ in matches)
    entity_lines = [(i, name) for i, indent, name in matches if indent == top]
    blocks = {}
    for k, (i, name) in enumerate(entity_lines):
        end = entity_lines[k + 1][0] if k + 1 < len(entity_lines) else len(lines)
        blocks[name] = "\n".join(lines[i:end])
    return blocks


def test_build_reads_tables_deploys_loads_and_saves_state(tmp_path, monkeypatch):
    w = tmp_path / "ws"
    sources = w / "sources"
    sources.mkdir(parents=True)
    (sources / "customers.csv").write_bytes(b"customer_id,name\n1,Ada\n2,Bob\n")
    (sources / "orders.csv").write_bytes(b"order_id,customer_id\n10,1\n11,2\n")
    (sources / "memo.md").write_bytes(b"# Memo\n\nNothing to see here.\n")

    db_path = tmp_path / "out" / "factpull.duckdb"
    db_path.parent.mkdir(parents=True)
    toml = (
        "[model]\n"
        "provider = \"none\"\n"
        "\n"
        "[output]\n"
        "duckdb_path = " + json.dumps(str(db_path)) + "\n"
    )
    (w / "factpull.toml").write_text(toml, encoding="utf-8")

    template = tmp_path / "template.duckdb"
    con = duckdb.connect(str(template))
    try:
        con.execute("CREATE TABLE main.customers (customer_id INTEGER, name VARCHAR)")
        con.execute("CREATE TABLE main.orders (order_id INTEGER, customer_id INTEGER)")
        con.execute("CHECKPOINT")
    finally:
        con.close()

    log_path = tmp_path / "dmt.log"
    fake = _write_fake_dmt(tmp_path, log_path, template)
    monkeypatch.setenv("FACTPULL_DMT", str(fake))

    rc = build_task.main(["build", "--workspace", str(w)])
    assert rc == 0

    logged = [line for line in log_path.read_text(encoding="utf-8").splitlines() if line.strip()]
    assert logged == ["compile", "plan", "apply", "test"]

    model_file = w / "model" / "models" / "factpull.yml"
    assert model_file.is_file()
    text = model_file.read_text(encoding="utf-8")
    blocks = _entity_blocks(text)
    assert "customers" in blocks, text
    assert "orders" in blocks, text
    orders_block = blocks["orders"]
    assert "foreign_keys:" in orders_block, text
    assert ("ref('customers')" in orders_block) or ("ref(''customers'')" in orders_block), text

    con = duckdb.connect(str(db_path), read_only=True)
    try:
        assert con.execute("SELECT count(*) FROM main.customers").fetchone()[0] == 2
        assert con.execute("SELECT count(*) FROM main.orders").fetchone()[0] == 2
    finally:
        con.close()

    state_path = w / ".factpull" / "state.json"
    assert state_path.is_file()
    state = json.loads(state_path.read_text(encoding="utf-8"))
    assert isinstance(state, dict)
    for key in ("sources/customers.csv", "sources/memo.md", "sources/orders.csv"):
        assert key in state, state