# hotdocs-criterion: sha256:66c79e150d13f8de4ede0eaf8f52e4c40a635d51c17c6162ef63ab03882ea0cf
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
    src = (
        "#!" + sys.executable + "\n"
        "import sys\n"
        "LOG = " + repr(str(log_path)) + "\n"
        "arg = sys.argv[1] if len(sys.argv) > 1 else ''\n"
        "with open(LOG, 'a', encoding='utf-8') as f:\n"
        "    f.write(arg + '\\n')\n"
        "if arg == " + repr("test") + ":\n"
        "    print(" + repr("Tests: 1 passed, 0 failed, 0 errored") + ")\n"
        "sys.exit(0)\n"
    )
    script.write_text(src, encoding="utf-8")
    os.chmod(script, os.stat(script).st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return script


def _entity_sections(text):
    lines = text.splitlines()
    pattern = re.compile(r"^(\s*)- name: (.+?)\s*$")
    matches = [(i, m) for i, line in enumerate(lines) for m in [pattern.match(line)] if m]
    assert matches, "no entities found in factpull.yml"
    level = min(len(m.group(1)) for _, m in matches)
    starts = [(i, m.group(2).strip().strip("'\"")) for i, m in matches if len(m.group(1)) == level]
    sections = {}
    for idx, (start, name) in enumerate(starts):
        end = starts[idx + 1][0] if idx + 1 < len(starts) else len(lines)
        sections[name] = "\n".join(lines[start:end])
    return sections


def test_build_runs_all_steps_and_saves_state(tmp_path, monkeypatch, capsys):
    w = tmp_path / "ws"
    sources = w / "sources"
    sources.mkdir(parents=True)
    (sources / "customers.csv").write_text("customer_id,name\n1,Ada\n2,Bob\n", encoding="utf-8")
    (sources / "orders.csv").write_text("order_id,customer_id\n10,1\n11,2\n", encoding="utf-8")
    (sources / "memo.md").write_text("# Memo\n\nSome notes.\n", encoding="utf-8")

    db_path = tmp_path / "out.duckdb"
    config = (
        "[model]\n"
        "provider = \"none\"\n"
        "\n"
        "[output]\n"
        "duckdb_path = " + repr(str(db_path)) + "\n"
    )
    (w / "factpull.toml").write_text(config, encoding="utf-8")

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
    captured = capsys.readouterr()
    assert rc == 0, captured.out + "\n" + captured.err

    log_lines = [l for l in log_path.read_text(encoding="utf-8").splitlines() if l != ""]
    assert log_lines == ["compile", "plan", "apply", "test"]

    model_file = w / "model" / "models" / "factpull.yml"
    assert model_file.is_file()
    text = model_file.read_text(encoding="utf-8")
    sections = _entity_sections(text)
    assert "customers" in sections
    assert "orders" in sections
    orders = sections["orders"]
    assert "foreign_keys:" in orders
    assert ("ref('customers')" in orders) or ("ref(''customers'')" in orders)
    assert "foreign_keys:" not in sections["customers"]

    con = duckdb.connect(str(db_path))
    try:
        assert con.execute("SELECT count(*) FROM main.customers").fetchone()[0] == 2
        assert con.execute("SELECT count(*) FROM main.orders").fetchone()[0] == 2
    finally:
        con.close()

    state_path = w / ".factpull" / "state.json"
    assert state_path.is_file()
    state = json.loads(state_path.read_text(encoding="utf-8"))
    for key in ("sources/customers.csv", "sources/memo.md", "sources/orders.csv"):
        assert key in state