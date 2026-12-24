# hotdocs-criterion: sha256:e2f6883a4dfb7d139b2232080d55871c85c22a66f80eceb361bb3634fd2d9f71
import json
import os
import re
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
        "                target = s[len('path:'):].strip()",
        "                if len(target) >= 2 and target[0] == target[-1] and target[0] in ('\"', \"'\"):",
        "                    target = target[1:-1]",
        "    if target:",
        "        shutil.copyfile(TEMPLATE, target)",
        "if arg == 'test':",
        "    print('Tests: 1 passed, 0 failed, 0 errored')",
        "sys.exit(0)",
    ]
    script_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    script_path.chmod(script_path.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return script_path


def _entity_blocks(text):
    blocks = {}
    current = None
    for line in text.splitlines():
        m = re.match(r"^- name: (.+)$", line)
        if m:
            current = m.group(1).strip().strip("'\"")
            blocks[current] = []
            continue
        if current is not None:
            blocks[current].append(line)
    return blocks


def _unquote(value):
    value = value.strip()
    if len(value) >= 2 and value[0] == "'" and value[-1] == "'":
        return value[1:-1].replace("''", "'")
    if len(value) >= 2 and value[0] == '"' and value[-1] == '"':
        return value[1:-1]
    return value


def test_ac_build_001_build_tables_workspace(tmp_path, monkeypatch):
    w = tmp_path / "ws"
    sources = w / "sources"
    sources.mkdir(parents=True)
    (sources / "customers.csv").write_bytes(b"customer_id,city\n1,Oslo\n2,Rome\n")
    (sources / "orders.csv").write_bytes(b"order_id,customer_id\n10,1\n11,2\n")
    (sources / "memo.md").write_bytes(b"# Memo\n\nSome notes.\n")

    duckdb_path = tmp_path / "factpull.duckdb"
    toml = (
        "[sources]\n"
        "paths = [\"sources\"]\n"
        "\n"
        "[model]\n"
        "provider = \"none\"\n"
        "\n"
        "[output]\n"
        "duckdb_path = " + repr(str(duckdb_path)) + "\n"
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
    dmt = _write_fake_dmt(tmp_path, log_path, template)
    monkeypatch.setenv(build_task.DMT_ENV, str(dmt))

    code = build_task.main(["build", "--workspace", str(w)])
    assert code == 0

    log_lines = [l for l in log_path.read_text(encoding="utf-8").splitlines() if l != ""]
    assert log_lines == ["compile", "plan", "apply", "test"]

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
            refs.append(_unquote(s[len("references:"):]))
    assert "ref('customers')" in refs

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