# hotdocs-criterion: sha256:85119756029a5b69a0d99e48a21f4f5cfbcdd189e409249af3e688e201807134
import json
import os
import re
import sys

import duckdb

import build_task


def _write_fake_dmt(tmp_path, log_path, template_path):
    script = tmp_path / "fake_dmt"
    src = (
        "#!" + sys.executable + "\n"
        "import os\n"
        "import shutil\n"
        "import sys\n"
        "LOG = " + repr(str(log_path)) + "\n"
        "TEMPLATE = " + repr(str(template_path)) + "\n"
        "arg = sys.argv[1] if len(sys.argv) > 1 else ''\n"
        "with open(LOG, 'a', encoding='utf-8') as f:\n"
        "    f.write(arg + '\\t' + os.getcwd() + '\\n')\n"
        "if arg == 'apply' and os.path.exists(TEMPLATE):\n"
        "    path = None\n"
        "    if os.path.exists('profiles.yml'):\n"
        "        with open('profiles.yml', encoding='utf-8') as f:\n"
        "            for line in f:\n"
        "                s = line.strip()\n"
        "                if s.startswith('path:'):\n"
        "                    path = s[len('path:'):].strip()\n"
        "                    if len(path) >= 2 and path[0] == path[-1] and path[0] in ('\\'', '\"'):\n"
        "                        path = path[1:-1]\n"
        "    if path:\n"
        "        shutil.copyfile(TEMPLATE, path)\n"
        "if arg == 'test':\n"
        "    print('Tests: 1 passed, 0 failed, 0 errored')\n"
        "sys.exit(0)\n"
    )
    script.write_text(src, encoding="utf-8")
    os.chmod(str(script), 0o755)
    return script


def _make_template(template_path):
    con = duckdb.connect(str(template_path))
    try:
        con.execute(
            "CREATE TABLE main.customers (customer_id VARCHAR, name VARCHAR, email VARCHAR)"
        )
        con.execute(
            "CREATE TABLE main.orders (order_id VARCHAR, customer_id VARCHAR, total VARCHAR)"
        )
    finally:
        con.close()


def _entity_blocks(text):
    lines = text.splitlines()
    blocks = {}
    current = None
    for line in lines:
        m = re.match(r"^- name:\s*['\"]?([A-Za-z0-9_]+)['\"]?\s*$", line)
        if m:
            current = m.group(1)
            blocks[current] = []
            continue
        if current is not None:
            if line and not line.startswith(" ") and not line.startswith("-"):
                current = None
                continue
            blocks[current].append(line)
    return blocks


def _foreign_keys(block_lines):
    fks = []
    in_fk = False
    item = None
    for line in block_lines:
        if re.match(r"^  foreign_keys:\s*$", line):
            in_fk = True
            continue
        if not in_fk:
            continue
        if re.match(r"^  [A-Za-z_]+:", line):
            break
        if line.startswith("  - "):
            if item is not None:
                fks.append(item)
            item = [line]
        elif item is not None:
            item.append(line)
    if item is not None:
        fks.append(item)
    return fks


def _fk_columns_and_reference(item_lines):
    columns = []
    reference = None
    section = None
    for line in item_lines:
        s = line.strip()
        if s.startswith("- "):
            s_body = s[2:]
        else:
            s_body = s
        key_match = re.match(r"^([A-Za-z_]+):\s*(.*)$", s_body)
        if key_match and not (s.startswith("- ") and section in ("columns", "referenced_columns") and not key_match.group(1) in ("name", "columns", "references", "referenced_columns")):
            key = key_match.group(1)
            value = key_match.group(2)
            if key in ("name", "columns", "references", "referenced_columns"):
                section = key
                if key == "references":
                    reference = value
                if key in ("columns", "referenced_columns") and value.startswith("["):
                    vals = [v.strip().strip("'\"") for v in value.strip("[]").split(",") if v.strip()]
                    if key == "columns":
                        columns.extend(vals)
                continue
        if s.startswith("- ") and section == "columns":
            columns.append(s[2:].strip().strip("'\""))
    return columns, reference


def test_build_models_customers_and_orders_with_fk_and_dmt_tests_pass(tmp_path, monkeypatch, capsys):
    ws = tmp_path / "ws"
    sources = ws / "sources"
    sources.mkdir(parents=True)
    (sources / "customers.csv").write_text(
        "customer_id,name,email\n"
        "1,Alice Smith,alice@example.com\n"
        "2,Bob Jones,bob@example.com\n"
        "3,Carol White,carol@example.com\n",
        encoding="utf-8",
    )
    (sources / "orders.csv").write_text(
        "order_id,customer_id,total\n"
        "100,1,10.50\n"
        "101,2,20.00\n"
        "102,1,5.25\n"
        "103,3,7.75\n",
        encoding="utf-8",
    )
    duckdb_path = ws / "factpull.duckdb"
    (ws / "factpull.toml").write_text(
        "[model]\n"
        "provider = \"none\"\n"
        "\n"
        "[output]\n"
        "duckdb_path = " + json.dumps(str(duckdb_path)) + "\n",
        encoding="utf-8",
    )

    log_path = tmp_path / "dmt.log"
    template_path = tmp_path / "template.duckdb"
    _make_template(template_path)
    fake = _write_fake_dmt(tmp_path, log_path, template_path)
    monkeypatch.setenv("FACTPULL_DMT", str(fake))
    monkeypatch.chdir(str(ws))

    repo_root = tmp_path / "repo"
    repo_root.mkdir()

    rc = build_task.main(["build", "--workspace", str(ws)], repo_root=str(repo_root))
    out = capsys.readouterr()

    assert rc == 0, "stdout:\n" + out.out + "\nstderr:\n" + out.err

    model_file = ws / "model" / "models" / "factpull.yml"
    assert model_file.is_file()
    text = model_file.read_text(encoding="utf-8")
    blocks = _entity_blocks(text)
    assert "customers" in blocks, text
    assert "orders" in blocks, text

    fks = _foreign_keys(blocks["orders"])
    found = False
    for item in fks:
        columns, reference = _fk_columns_and_reference(item)
        if reference is None:
            continue
        ref_match = re.search(r"ref\(\s*'+([A-Za-z0-9_]+)'+\s*\)", reference)
        if ref_match and ref_match.group(1) == "customers" and "customer_id" in columns:
            found = True
    assert found, text

    assert log_path.is_file()
    entries = [line.split("\t", 1) for line in log_path.read_text(encoding="utf-8").splitlines() if line]
    test_runs = [e for e in entries if e[0] == "test"]
    assert test_runs, entries
    model_dir = os.path.realpath(str(ws / "model"))
    assert any(os.path.realpath(e[1]) == model_dir for e in test_runs), entries

    assert "Tests: 1 passed, 0 failed, 0 errored" in out.out
    assert "Build complete" in out.out
    assert "Build finished with failing tests" not in out.out