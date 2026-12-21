# hotdocs-criterion: sha256:dc09733445783d95e28bee23d0281b6e38d1804e11d29e0f7bb8d3b5cd7f0866
import json
import os
import stat
import sys
from pathlib import Path

import duckdb

import build_task


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _write_fake_dmt(tmp_path, log_path):
    script = tmp_path / "fake_dmt.py"
    src = (
        "#!" + sys.executable + "\n"
        "import sys\n"
        "LOG = " + repr(str(log_path)) + "\n"
        "arg = sys.argv[1] if len(sys.argv) > 1 else ''\n"
        "with open(LOG, 'a', encoding='utf-8') as f:\n"
        "    f.write(arg + '\\n')\n"
        "if arg == 'test':\n"
        "    print(" + repr("Tests: 1 passed, 0 failed, 0 errored") + ")\n"
        "sys.exit(0)\n"
    )
    script.write_text(src, encoding="utf-8")
    script.chmod(script.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return script


def _entity_blocks(text):
    lines = text.splitlines()
    start = None
    for i, line in enumerate(lines):
        if line.strip() == "entities:" and not line.startswith(" "):
            start = i
            break
    assert start is not None, "no entities key in factpull.yml"
    indent = None
    for line in lines[start + 1:]:
        if line.strip():
            indent = line[: len(line) - len(line.lstrip(" "))]
            break
    assert indent is not None and lines[start + 1:], "empty entities list"
    blocks = []
    current = None
    for line in lines[start + 1:]:
        if line.strip() and not line.startswith(" ") and not line.startswith("-") and indent == "":
            break
        if line.strip() and indent != "" and not line.startswith(indent):
            break
        if line.startswith(indent + "- "):
            current = [line]
            blocks.append(current)
        elif current is not None:
            current.append(line)
    result = {}
    for block in blocks:
        name = None
        first = block[0][len(indent) + 2:]
        if first.startswith("name:"):
            name = first[len("name:"):].strip()
        else:
            item_indent = indent + "  "
            for line in block[1:]:
                if line.startswith(item_indent + "name:"):
                    name = line[len(item_indent + "name:"):].strip()
                    break
        assert name is not None, "entity without a name"
        name = name.strip("'\"")
        result[name] = block
    return result


def test_build_full_run(tmp_path, monkeypatch):
    workspace = tmp_path / "ws"
    sources = workspace / "sources"
    sources.mkdir(parents=True)
    (sources / "customers.csv").write_text("customer_id,name\n1,Ada\n2,Bob\n", encoding="utf-8")
    (sources / "orders.csv").write_text("order_id,customer_id\n10,1\n11,2\n", encoding="utf-8")
    (sources / "memo.md").write_text("# Memo\n\nSome notes.\n", encoding="utf-8")

    duckdb_path = tmp_path / "out.duckdb"
    toml = (
        "[model]\n"
        "provider = \"none\"\n"
        "\n"
        "[output]\n"
        "duckdb_path = " + json.dumps(str(duckdb_path)) + "\n"
    )
    (workspace / "factpull.toml").write_text(toml, encoding="utf-8")

    log_path = tmp_path / "dmt.log"
    fake = _write_fake_dmt(tmp_path, log_path)
    monkeypatch.setenv("FACTPULL_DMT", str(fake))

    con = duckdb.connect(str(duckdb_path))
    try:
        con.execute("CREATE TABLE main.customers (customer_id INTEGER, name VARCHAR)")
        con.execute("CREATE TABLE main.orders (order_id INTEGER, customer_id INTEGER)")
    finally:
        con.close()

    w = str(workspace)
    rc = build_task.main(["build", "--workspace", w])
    assert rc == 0

    log_lines = log_path.read_text(encoding="utf-8").splitlines()
    assert log_lines == ["compile", "plan", "apply", "test"]

    model_file = workspace / "model" / "models" / "factpull.yml"
    assert model_file.is_file()
    text = model_file.read_text(encoding="utf-8")
    entities = _entity_blocks(text)
    assert "customers" in entities
    assert "orders" in entities

    orders_block = entities["orders"]
    assert any(line.strip() == "foreign_keys:" for line in orders_block), "orders has no foreign_keys"
    fk_start = next(i for i, line in enumerate(orders_block) if line.strip() == "foreign_keys:")
    accepted = {
        "ref('customers')",
        "\"ref('customers')\"",
        "'ref(''customers'')'",
    }
    refs = []
    for line in orders_block[fk_start + 1:]:
        stripped = line.strip()
        if stripped.startswith("- "):
            stripped = stripped[2:].strip()
        if stripped.startswith("references:"):
            refs.append(stripped[len("references:"):].strip())
    assert any(r in accepted for r in refs), refs

    con = duckdb.connect(str(duckdb_path), read_only=True)
    try:
        assert con.execute("SELECT count(*) FROM main.customers").fetchone()[0] == 2
        assert con.execute("SELECT count(*) FROM main.orders").fetchone()[0] == 2
    finally:
        con.close()

    state_path = workspace / ".factpull" / "state.json"
    assert state_path.is_file()
    state = json.loads(state_path.read_text(encoding="utf-8"))
    assert isinstance(state, dict)
    assert set(state.keys()) == {
        "sources/customers.csv",
        "sources/memo.md",
        "sources/orders.csv",
    }