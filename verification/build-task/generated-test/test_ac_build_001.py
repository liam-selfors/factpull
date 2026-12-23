# hotdocs-criterion: sha256:7bf75c1b32616548b9598ac4f7256ccdd1f0187764a58feb5ce1afb5c539e6ca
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
    script = tmp_path / "fake_dmt.py"
    src = (
        "#!" + sys.executable + "\n"
        "import os\n"
        "import shutil\n"
        "import sys\n"
        "LOG = " + repr(str(log_path)) + "\n"
        "TEMPLATE = " + repr(str(template_path)) + "\n"
        "args = sys.argv[1:]\n"
        "cmd = args[0] if args else ''\n"
        "with open(LOG, 'a', encoding='utf-8') as fh:\n"
        "    fh.write(cmd + '\\n')\n"
        "def profile_path():\n"
        "    with open('profiles.yml', encoding='utf-8') as fh:\n"
        "        for line in fh:\n"
        "            s = line.strip()\n"
        "            if s.startswith('path:'):\n"
        "                v = s[len('path:'):].strip()\n"
        "                if len(v) >= 2 and v[0] == v[-1] and v[0] in (\"'\", '\"'):\n"
        "                    q = v[0]\n"
        "                    v = v[1:-1]\n"
        "                    if q == \"'\":\n"
        "                        v = v.replace(\"''\", \"'\")\n"
        "                return v\n"
        "    return None\n"
        "if cmd == 'apply' and os.path.exists(TEMPLATE):\n"
        "    dest = profile_path()\n"
        "    if dest:\n"
        "        shutil.copyfile(TEMPLATE, dest)\n"
        "if cmd == 'test':\n"
        "    print('Tests: 1 passed, 0 failed, 0 errored')\n"
        "sys.exit(0)\n"
    )
    script.write_text(src, encoding="utf-8")
    os.chmod(script, os.stat(script).st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return script


def _entity_sections(text):
    lines = text.splitlines()
    pattern = re.compile(r"^(\s*)- name: (.*)$")
    hits = []
    for i, line in enumerate(lines):
        m = pattern.match(line)
        if m:
            hits.append((i, len(m.group(1)), m.group(2).strip().strip("'\"")))
    assert hits, "no '- name:' entries in factpull.yml"
    level = min(h[1] for h in hits)
    starts = [h for h in hits if h[1] == level]
    sections = {}
    for idx, (i, _, name) in enumerate(starts):
        end = starts[idx + 1][0] if idx + 1 < len(starts) else len(lines)
        sections[name] = "\n".join(lines[i:end])
    return sections


def test_build_tables_only_workspace(tmp_path, monkeypatch):
    w = tmp_path / "ws"
    sources = w / "sources"
    sources.mkdir(parents=True)
    (sources / "customers.csv").write_text("customer_id,city\n1,Oslo\n2,Rome\n", encoding="utf-8")
    (sources / "orders.csv").write_text("order_id,customer_id\n10,1\n11,2\n", encoding="utf-8")
    (sources / "memo.md").write_text("# Memo\n\nNotes about customers.\n", encoding="utf-8")

    duckdb_path = tmp_path / "factpull.duckdb"
    (w / "factpull.toml").write_text(
        "[model]\n"
        "provider = \"none\"\n"
        "\n"
        "[output]\n"
        "duckdb_path = " + json.dumps(str(duckdb_path)) + "\n",
        encoding="utf-8",
    )

    template = tmp_path / "template.duckdb"
    con = duckdb.connect(str(template))
    con.execute("CREATE TABLE main.customers (customer_id INTEGER, city VARCHAR)")
    con.execute("CREATE TABLE main.orders (order_id INTEGER, customer_id INTEGER)")
    con.execute("CHECKPOINT")
    con.close()

    log_path = tmp_path / "dmt.log"
    fake = _write_fake_dmt(tmp_path, log_path, template)
    monkeypatch.setenv("FACTPULL_DMT", str(fake))

    rc = build_task.main(["build", "--workspace", str(w)])
    assert rc == 0

    logged = [l for l in log_path.read_text(encoding="utf-8").splitlines() if l.strip()]
    assert logged == ["compile", "plan", "apply", "test"]

    model_file = w / "model" / "models" / "factpull.yml"
    assert model_file.is_file()
    text = model_file.read_text(encoding="utf-8")
    sections = _entity_sections(text)
    assert "customers" in sections
    assert "orders" in sections
    orders_section = sections["orders"]
    assert "foreign_keys" in orders_section
    assert "ref('customers')" in orders_section or "ref(''customers'')" in orders_section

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