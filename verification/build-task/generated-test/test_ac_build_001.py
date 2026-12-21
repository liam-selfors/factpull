# hotdocs-criterion: sha256:6d2855c0155525e07816872842c59b156c749ec0c60d7365f4df3f22899de49f
import json
import os
import re
import stat
import sys

import duckdb

import build_task


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _write_fake_dmt(tmp_path, log_path):
    script = tmp_path / "fake_dmt"
    src = (
        "#!" + sys.executable + "\n"
        "import sys\n"
        "with open(" + repr(str(log_path)) + ", 'a', encoding='utf-8') as f:\n"
        "    f.write(sys.argv[1] + '\\n')\n"
        "if sys.argv[1] == " + repr("test") + ":\n"
        "    print(" + repr("Tests: 1 passed, 0 failed, 0 errored") + ")\n"
        "sys.exit(0)\n"
    )
    script.write_text(src, encoding="utf-8")
    script.chmod(script.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return script


def _entity_blocks(text):
    lines = text.splitlines()
    matches = []
    for i, line in enumerate(lines):
        m = re.match(r"^( *)- name: (.+?)\s*$", line)
        if m:
            matches.append((i, len(m.group(1)), m.group(2).strip().strip("'\"")))
    assert matches, text
    min_indent = min(ind for _, ind, _ in matches)
    starts = [(i, name) for i, ind, name in matches if ind == min_indent]
    blocks = {}
    for k, (i, name) in enumerate(starts):
        end = starts[k + 1][0] if k + 1 < len(starts) else len(lines)
        blocks[name] = "\n".join(lines[i:end])
    return blocks


def test_build_full_run(tmp_path, monkeypatch, capsys):
    w = tmp_path / "w"
    sources = w / "sources"
    sources.mkdir(parents=True)
    (sources / "customers.csv").write_text("customer_id,name\n1,Ada\n2,Bob\n", encoding="utf-8")
    (sources / "orders.csv").write_text("order_id,customer_id\n10,1\n11,2\n", encoding="utf-8")
    (sources / "memo.md").write_text("# Memo\n\nSome notes.\n", encoding="utf-8")

    duckdb_path = tmp_path / "fp.duckdb"
    toml = (
        "[model]\n"
        "provider = \"none\"\n"
        "\n"
        "[output]\n"
        "duckdb_path = " + json.dumps(str(duckdb_path)) + "\n"
    )
    (w / "factpull.toml").write_text(toml, encoding="utf-8")

    log_path = tmp_path / "dmt.log"
    dmt = _write_fake_dmt(tmp_path, log_path)
    monkeypatch.setenv("FACTPULL_DMT", str(dmt))

    con = duckdb.connect(str(duckdb_path))
    try:
        con.execute("CREATE TABLE main.customers (customer_id INTEGER, name VARCHAR)")
        con.execute("CREATE TABLE main.orders (order_id INTEGER, customer_id INTEGER)")
    finally:
        con.close()

    rc = build_task.main(["build", "--workspace", str(w)])
    out = capsys.readouterr()
    assert rc == 0, out.out + "\n" + out.err

    logged = log_path.read_text(encoding="utf-8").splitlines()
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

    con = duckdb.connect(str(duckdb_path))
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
        assert key in state