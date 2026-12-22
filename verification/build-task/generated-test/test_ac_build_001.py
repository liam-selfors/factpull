# hotdocs-criterion: sha256:b7846b6c96495711154a25bac498f8c4d4ee0f13077d6ecc3f5c670ed68b4d33
import json
import os
import stat
import sys

import duckdb

import build_task


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _write_fake_dmt(tmp_path, log_path, template_path):
    script_path = tmp_path / "fake_dmt.py"
    lines = [
        "#!" + sys.executable,
        "import os",
        "import shutil",
        "import sys",
        "LOG = " + repr(str(log_path)),
        "TEMPLATE = " + repr(str(template_path)),
        "arg = sys.argv[1] if len(sys.argv) > 1 else ''",
        "with open(LOG, 'a', encoding='utf-8') as f:",
        "    f.write(arg + '\\n')",
        "if arg == 'apply' and os.path.exists(TEMPLATE):",
        "    target = None",
        "    with open('profiles.yml', encoding='utf-8') as f:",
        "        for line in f:",
        "            s = line.strip()",
        "            if s.startswith('path:'):",
        "                v = s[len('path:'):].strip()",
        "                if len(v) >= 2 and v[0] == v[-1] and v[0] in ('\\'', '\"'):",
        "                    v = v[1:-1]",
        "                target = v",
        "    if target:",
        "        shutil.copyfile(TEMPLATE, target)",
        "if arg == 'test':",
        "    print('Tests: 1 passed, 0 failed, 0 errored')",
        "sys.exit(0)",
        "",
    ]
    script_path.write_text("\n".join(lines), encoding="utf-8")
    mode = os.stat(script_path).st_mode
    os.chmod(script_path, mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return script_path


def _unquote_yaml_scalar(text):
    v = text.strip()
    if len(v) >= 2 and v[0] == "'" and v[-1] == "'":
        return v[1:-1].replace("''", "'")
    if len(v) >= 2 and v[0] == '"' and v[-1] == '"':
        return v[1:-1]
    return v


def _entity_blocks(text):
    blocks = {}
    current = None
    in_entities = False
    for line in text.splitlines():
        if line.startswith("entities:"):
            in_entities = True
            continue
        if not in_entities:
            continue
        if line.startswith("- name:"):
            current = _unquote_yaml_scalar(line[len("- name:"):])
            blocks[current] = []
            continue
        if line and not line.startswith(" ") and not line.startswith("-"):
            in_entities = False
            current = None
            continue
        if current is not None:
            blocks[current].append(line)
    return blocks


def test_build_duckdb_end_to_end(tmp_path, monkeypatch):
    w = tmp_path / "ws"
    sources = w / "sources"
    sources.mkdir(parents=True)
    (sources / "customers.csv").write_text("customer_id,city\n1,Oslo\n2,Rome\n", encoding="utf-8")
    (sources / "orders.csv").write_text("order_id,customer_id\n10,1\n11,2\n", encoding="utf-8")
    (sources / "memo.md").write_text("# Memo\n\nSome notes.\n", encoding="utf-8")

    duckdb_path = tmp_path / "factpull.duckdb"
    toml = (
        "[model]\n"
        + "provider = " + repr("none") + "\n"
        + "\n[output]\n"
        + "duckdb_path = " + repr(str(duckdb_path)) + "\n"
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
    fake_dmt = _write_fake_dmt(tmp_path, log_path, template_path)
    monkeypatch.setenv("FACTPULL_DMT", str(fake_dmt))

    rc = build_task.main(["build", "--workspace", str(w)])
    assert rc == 0

    logged = [l for l in log_path.read_text(encoding="utf-8").splitlines() if l != ""]
    assert logged == ["compile", "plan", "apply", "test"]

    model_file = w / "model" / "models" / "factpull.yml"
    assert model_file.is_file()
    text = model_file.read_text(encoding="utf-8")
    blocks = _entity_blocks(text)
    assert "customers" in blocks
    assert "orders" in blocks

    order_refs = []
    for line in blocks["orders"]:
        s = line.strip()
        if s.startswith("- "):
            s = s[2:].strip()
        if s.startswith("references:"):
            order_refs.append(_unquote_yaml_scalar(s[len("references:"):]))
    assert "ref('customers')" in order_refs
    assert any(l.strip().startswith("foreign_keys:") for l in blocks["orders"])

    con = duckdb.connect(str(duckdb_path), read_only=True)
    try:
        n_customers = con.execute("SELECT count(*) FROM main.customers").fetchone()[0]
        n_orders = con.execute("SELECT count(*) FROM main.orders").fetchone()[0]
    finally:
        con.close()
    assert n_customers == 2
    assert n_orders == 2

    state_path = w / ".factpull" / "state.json"
    assert state_path.is_file()
    state = json.loads(state_path.read_text(encoding="utf-8"))
    assert set(state.keys()) == {
        "sources/customers.csv",
        "sources/memo.md",
        "sources/orders.csv",
    }