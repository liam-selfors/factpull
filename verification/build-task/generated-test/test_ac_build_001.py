# hotdocs-criterion: sha256:e6e6a387d7815afa51bfe279d49bcdaa894d36c930f73e6566af30dd52742c83
import json
import os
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
        "LOG = " + repr(str(log_path)) + "\n"
        "arg = sys.argv[1] if len(sys.argv) > 1 else ''\n"
        "with open(LOG, 'a', encoding='utf-8') as fh:\n"
        "    fh.write(arg + '\\n')\n"
        "if arg == 'test':\n"
        "    print(" + repr("Tests: 1 passed, 0 failed, 0 errored") + ")\n"
        "sys.exit(0)\n"
    )
    script.write_text(source, encoding="utf-8")
    mode = os.stat(script).st_mode
    os.chmod(script, mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return script


def _entity_blocks(text):
    blocks = {}
    current = None
    lines = []
    for line in text.splitlines():
        if line.startswith("- name: "):
            if current is not None:
                blocks[current] = lines
            current = line[len("- name: "):].strip().strip("'\"")
            lines = [line]
        elif current is not None:
            if line and not line.startswith(" ") and not line.startswith("-"):
                blocks[current] = lines
                current = None
                lines = []
            else:
                lines.append(line)
    if current is not None:
        blocks[current] = lines
    return blocks


def _normalize_ref(value):
    v = value.strip()
    if len(v) >= 2 and v[0] == v[-1] and v[0] in ("'", '"'):
        quote = v[0]
        v = v[1:-1]
        if quote == "'":
            v = v.replace("''", "'")
    return v


def test_build_runs_steps_and_loads_tables(tmp_path, monkeypatch):
    w = tmp_path / "ws"
    sources = w / "sources"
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
    (w / "factpull.toml").write_text(toml, encoding="utf-8")

    con = duckdb.connect(str(duckdb_path))
    try:
        con.execute("CREATE TABLE main.customers (customer_id INTEGER, name VARCHAR)")
        con.execute("CREATE TABLE main.orders (order_id INTEGER, customer_id INTEGER)")
    finally:
        con.close()

    log_path = tmp_path / "dmt.log"
    fake = _write_fake_dmt(tmp_path, log_path)
    monkeypatch.setenv(build_task.DMT_ENV, str(fake))

    rc = build_task.main(["build", "--workspace", str(w)])
    assert rc == 0

    logged = log_path.read_text(encoding="utf-8").splitlines()
    assert logged == ["compile", "plan", "apply", "test"]

    model_file = w / "model" / "models" / "factpull.yml"
    assert model_file.is_file()
    text = model_file.read_text(encoding="utf-8")
    blocks = _entity_blocks(text)
    assert "customers" in blocks, text
    assert "orders" in blocks, text

    orders_lines = blocks["orders"]
    assert any(l.strip() == "foreign_keys:" for l in orders_lines), text
    refs = []
    for l in orders_lines:
        s = l.strip().lstrip("- ").strip()
        if s.startswith("references:"):
            refs.append(_normalize_ref(s[len("references:"):]))
    assert "ref('customers')" in refs, text

    con = duckdb.connect(str(duckdb_path))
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