# hotdocs-criterion: sha256:c101df219b589538cb683a17e7b2a3df13d46757fd62056795f46b4b07035e99
import json
import os
import re
import stat
import sys

import duckdb

import build_task


def make_fake_dmt(tmp_path, log_path, template_path):
    script = tmp_path / "fake_dmt.py"
    src = (
        "#!" + sys.executable + "\n"
        "import os\n"
        "import shutil\n"
        "import sys\n"
        "LOG = " + repr(str(log_path)) + "\n"
        "TEMPLATE = " + repr(str(template_path)) + "\n"
        "args = sys.argv[1:]\n"
        "first = args[0] if args else ''\n"
        "with open(LOG, 'a', encoding='utf-8') as fh:\n"
        "    fh.write(first + '\\n')\n"
        "def profile_path():\n"
        "    with open('profiles.yml', encoding='utf-8') as fh:\n"
        "        for line in fh:\n"
        "            s = line.strip()\n"
        "            if s.startswith('path:'):\n"
        "                v = s[len('path:'):].strip()\n"
        "                if len(v) >= 2 and v[0] == v[-1] and v[0] in ('\"', \"'\"):\n"
        "                    q = v[0]\n"
        "                    v = v[1:-1]\n"
        "                    if q == \"'\":\n"
        "                        v = v.replace(\"''\", \"'\")\n"
        "                return v\n"
        "    return None\n"
        "if first == 'apply' and os.path.exists(TEMPLATE):\n"
        "    p = profile_path()\n"
        "    if p:\n"
        "        shutil.copyfile(TEMPLATE, p)\n"
        "if first == 'test':\n"
        "    print('Tests: 1 passed, 0 failed, 0 errored')\n"
        "sys.exit(0)\n"
    )
    script.write_text(src, encoding="utf-8")
    os.chmod(script, os.stat(script).st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return script


def unquote(v):
    v = v.strip()
    if len(v) >= 2 and v[0] == "'" and v[-1] == "'":
        return v[1:-1].replace("''", "'")
    if len(v) >= 2 and v[0] == '"' and v[-1] == '"':
        return v[1:-1]
    return v


def entity_blocks(text):
    lines = text.splitlines()
    pat = re.compile(r"^(\s*)- name: (.+)$")
    matches = [(i, len(m.group(1)), unquote(m.group(2))) for i, line in enumerate(lines)
               for m in [pat.match(line)] if m]
    assert matches, text
    top = min(indent for _, indent, _ in matches)
    tops = [(i, name) for i, indent, name in matches if indent == top]
    blocks = {}
    for k, (i, name) in enumerate(tops):
        end = tops[k + 1][0] if k + 1 < len(tops) else len(lines)
        blocks[name] = lines[i:end]
    return blocks


def test_build_tables_end_to_end(tmp_path, monkeypatch):
    w = tmp_path / "ws"
    sources = w / "sources"
    sources.mkdir(parents=True)
    (sources / "customers.csv").write_text("customer_id,city\n1,Oslo\n2,Rome\n", encoding="utf-8")
    (sources / "orders.csv").write_text("order_id,customer_id\n10,1\n11,2\n", encoding="utf-8")
    (sources / "memo.md").write_text("# Memo\n\nSome notes.\n", encoding="utf-8")

    duckdb_path = tmp_path / "factpull.duckdb"
    toml = (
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
    script = make_fake_dmt(tmp_path, log_path, template)
    monkeypatch.setenv("FACTPULL_DMT", str(script))

    rc = build_task.main(["build", "--workspace", str(w)])
    assert rc == 0

    log = log_path.read_text(encoding="utf-8").splitlines()
    assert log == ["compile", "plan", "apply", "test"]

    model_file = w / "model" / "models" / "factpull.yml"
    assert model_file.is_file()
    text = model_file.read_text(encoding="utf-8")
    blocks = entity_blocks(text)
    assert "customers" in blocks
    assert "orders" in blocks
    refs = []
    for line in blocks["orders"]:
        s = line.strip()
        if s.startswith("- "):
            s = s[2:].strip()
        if s.startswith("references:"):
            refs.append(unquote(s[len("references:"):]))
    assert "ref('customers')" in refs, text

    con = duckdb.connect(str(duckdb_path), read_only=True)
    try:
        assert con.execute("SELECT count(*) FROM main.customers").fetchone()[0] == 2
        assert con.execute("SELECT count(*) FROM main.orders").fetchone()[0] == 2
    finally:
        con.close()

    state = json.loads((w / ".factpull" / "state.json").read_text(encoding="utf-8"))
    assert isinstance(state, dict)
    assert {"sources/customers.csv", "sources/memo.md", "sources/orders.csv"} <= set(state.keys())