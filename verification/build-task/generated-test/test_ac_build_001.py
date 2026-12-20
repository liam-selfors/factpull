# hotdocs-criterion: sha256:9b6b8b1f8e2e97ad99d61faf52b54db9d3bebbe27ca97a13fa19857c8bd13e00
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
    script = tmp_path / "fake_dmt.py"
    source = (
        "#!" + sys.executable + "\n"
        "import sys\n"
        "cmd = sys.argv[1] if len(sys.argv) > 1 else ''\n"
        "with open(" + repr(str(log_path)) + ", 'a', encoding='utf-8') as fh:\n"
        "    fh.write(cmd + '\\n')\n"
        "if cmd == 'test':\n"
        "    print(" + repr("Tests: 1 passed, 0 failed, 0 errored") + ")\n"
        "sys.exit(0)\n"
    )
    script.write_text(source, encoding="utf-8")
    mode = os.stat(script).st_mode
    os.chmod(script, mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return script


def _entity_blocks(text):
    lines = text.splitlines()
    pattern = re.compile(r"^(\s*)- name: (\S+)\s*$")
    matches = []
    for i, line in enumerate(lines):
        m = pattern.match(line)
        if m:
            matches.append((i, len(m.group(1)), m.group(2).strip("'\"")))
    assert matches, "no entity items found in factpull.yml"
    min_indent = min(ind for _, ind, _ in matches)
    tops = [(i, name) for i, ind, name in matches if ind == min_indent]
    blocks = {}
    for k, (i, name) in enumerate(tops):
        end = tops[k + 1][0] if k + 1 < len(tops) else len(lines)
        blocks[name] = "\n".join(lines[i:end])
    return blocks


def test_build_runs_all_steps_and_loads_tables(tmp_path, monkeypatch):
    w = tmp_path / "ws"
    sources = w / "sources"
    sources.mkdir(parents=True)
    (sources / "customers.csv").write_text("customer_id,name\n1,Ada\n2,Bob\n", encoding="utf-8")
    (sources / "orders.csv").write_text("order_id,customer_id\n10,1\n11,2\n", encoding="utf-8")
    (sources / "memo.md").write_text("# Memo\n\nSome notes.\n", encoding="utf-8")

    db_path = tmp_path / "factpull.duckdb"
    (w / "factpull.toml").write_text(
        "[output]\n" + "duckdb_path = " + json.dumps(str(db_path)) + "\n",
        encoding="utf-8",
    )

    log_path = tmp_path / "dmt.log"
    dmt = _write_fake_dmt(tmp_path, log_path)
    monkeypatch.setenv("FACTPULL_DMT", str(dmt))

    con = duckdb.connect(str(db_path))
    try:
        con.execute("CREATE TABLE main.customers (customer_id INTEGER, name VARCHAR)")
        con.execute("CREATE TABLE main.orders (order_id INTEGER, customer_id INTEGER)")
    finally:
        con.close()

    rc = build_task.main(["build", "--workspace", str(w)])
    assert rc == 0

    log_lines = log_path.read_text(encoding="utf-8").splitlines()
    assert log_lines == ["compile", "plan", "apply", "test"]

    model_file = w / "model" / "models" / "factpull.yml"
    assert model_file.is_file()
    text = model_file.read_text(encoding="utf-8")
    blocks = _entity_blocks(text)
    assert "customers" in blocks
    assert "orders" in blocks
    orders_block = blocks["orders"]
    assert "foreign_keys:" in orders_block
    ref_lines = [ln for ln in orders_block.splitlines() if "references:" in ln]
    assert ref_lines, "orders declares no foreign key reference"
    assert any(
        re.search(r"ref\('{1,2}customers'{1,2}\)", ln) for ln in ref_lines
    ), ref_lines
    assert "foreign_keys:" not in blocks["customers"]

    con = duckdb.connect(str(db_path))
    try:
        assert con.execute("SELECT count(*) FROM main.customers").fetchone()[0] == 2
        assert con.execute("SELECT count(*) FROM main.orders").fetchone()[0] == 2
    finally:
        con.close()

    state_path = w / ".factpull" / "state.json"
    assert state_path.is_file()
    state = json.loads(state_path.read_text(encoding="utf-8"))
    assert sorted(state.keys()) == [
        "sources/customers.csv",
        "sources/memo.md",
        "sources/orders.csv",
    ]