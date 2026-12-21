# hotdocs-criterion: sha256:821024e743c970d77f86c7839923071dd00d0e8aa42f1dc692e7b931247b50a6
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
    src = (
        "#!" + sys.executable + "\n"
        "import os\n"
        "import sys\n"
        "arg = sys.argv[1] if len(sys.argv) > 1 else ''\n"
        "with open(" + repr(str(log_path)) + ", 'a', encoding='utf-8') as fh:\n"
        "    fh.write(arg + '\\t' + os.path.realpath(os.getcwd()) + '\\n')\n"
        "if arg == 'test':\n"
        "    print('PASS foreign_key__orders__customers')\n"
        "    print('Tests: 1 passed, 0 failed, 0 errored')\n"
        "sys.exit(0)\n"
    )
    script.write_text(src, encoding="utf-8")
    script.chmod(script.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return script


def _make_workspace(tmp_path):
    ws = tmp_path / "ws"
    (ws / "sources").mkdir(parents=True)
    db_path = tmp_path / "factpull.duckdb"
    toml = (
        "[model]\n"
        "provider = \"none\"\n"
        "\n"
        "[output]\n"
        "duckdb_path = " + json.dumps(str(db_path)) + "\n"
    )
    (ws / "factpull.toml").write_text(toml, encoding="utf-8")
    (ws / "sources" / "customers.csv").write_text(
        "customer_id,name,email\n"
        "1,Ann Lee,ann@example.com\n"
        "2,Bob Ray,bob@example.com\n"
        "3,Cy Fox,cy@example.com\n",
        encoding="utf-8",
    )
    (ws / "sources" / "orders.csv").write_text(
        "order_id,customer_id,total\n"
        "10,1,9.50\n"
        "11,2,20.00\n"
        "12,1,5.25\n"
        "13,3,7.00\n",
        encoding="utf-8",
    )
    return ws, db_path


def _precreate_tables(db_path):
    # The fake dmt creates no tables, so create them here. Extra nullable
    # columns hedge against a surrogate key; COPY names its columns.
    con = duckdb.connect(str(db_path))
    try:
        con.execute(
            'CREATE TABLE main."customers" ("customers_key" VARCHAR, "customer_id" VARCHAR, '
            '"name" VARCHAR, "email" VARCHAR)'
        )
        con.execute(
            'CREATE TABLE main."orders" ("orders_key" VARCHAR, "order_id" VARCHAR, '
            '"customer_id" VARCHAR, "total" VARCHAR)'
        )
    finally:
        con.close()


def _entity_blocks(text):
    blocks = {}
    current = None
    lines = []
    for line in text.splitlines():
        if line.startswith("- name:") or line.startswith("-   name:"):
            if current is not None:
                blocks[current] = lines
            current = line.split(":", 1)[1].strip().strip("'\"")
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


def _foreign_key_text(block_lines):
    out = []
    inside = False
    for line in block_lines:
        stripped = line.strip()
        indent = len(line) - len(line.lstrip(" "))
        if stripped.startswith("foreign_keys:"):
            inside = True
            fk_indent = indent
            out.append(line)
            continue
        if inside:
            if stripped and indent <= fk_indent and not stripped.startswith("-"):
                break
            if stripped and indent < fk_indent:
                break
            out.append(line)
    return "\n".join(out)


def test_cs_model_001_build_declares_entities_and_foreign_key(tmp_path, monkeypatch, capsys):
    ws, db_path = _make_workspace(tmp_path)
    log_path = tmp_path / "dmt.log"
    fake = _write_fake_dmt(tmp_path, log_path)
    monkeypatch.setenv("FACTPULL_DMT", str(fake))
    _precreate_tables(db_path)

    repo_root = tmp_path / "repo"
    repo_root.mkdir()
    monkeypatch.chdir(ws)

    rc = build_task.main(["build", "--workspace", str(ws)], repo_root=str(repo_root))
    captured = capsys.readouterr()

    assert rc == 0, "stdout:\n" + captured.out + "\nstderr:\n" + captured.err

    model_file = ws / "model" / "models" / "factpull.yml"
    assert model_file.is_file()
    text = model_file.read_text(encoding="utf-8")
    blocks = _entity_blocks(text)
    assert "customers" in blocks, text
    assert "orders" in blocks, text

    fk_text = _foreign_key_text(blocks["orders"])
    assert "foreign_keys:" in fk_text, text
    normalized = fk_text.replace("''", "'").replace('"', "")
    assert "ref('customers')" in normalized, text
    assert "customer_id" in normalized, text

    # dmt test ran in model/ and reported 0 failed tests
    assert log_path.is_file()
    entries = [ln.split("\t") for ln in log_path.read_text(encoding="utf-8").splitlines() if ln]
    model_dir = os.path.realpath(str(ws / "model"))
    test_runs = [e for e in entries if e[0] == "test"]
    assert test_runs, entries
    assert all(e[1] == model_dir for e in test_runs), entries
    assert "Tests: 1 passed, 0 failed, 0 errored" in captured.out
    assert "Build complete" in captured.out
    assert "Build finished with failing tests" not in captured.out