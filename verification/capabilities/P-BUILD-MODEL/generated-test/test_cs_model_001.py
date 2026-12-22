# hotdocs-criterion: sha256:abf6240fe02e62ca43b653453c1f718c861bc664eb060c97838dad72564d24a7
"""CS-MODEL-001: factpull build with the real dmt writes a model whose orders
entity has a foreign key to customers, and dmt's tests pass on the result."""

import csv
import os
import subprocess
import sys

import yaml

import build_task


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _real_dmt():
    path = os.path.join(os.path.dirname(sys.executable), "dmt")
    assert os.path.isfile(path), "real dmt command not found at " + repr(path)
    assert os.access(path, os.X_OK), "real dmt command is not executable: " + repr(path)
    return path


def _write_csv(path, header, rows):
    with open(path, "w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow(header)
        for row in rows:
            writer.writerow(row)


def test_cs_model_001_build_writes_foreign_key_and_dmt_tests_pass(tmp_path, monkeypatch, capsys):
    dmt = _real_dmt()
    monkeypatch.setenv("FACTPULL_DMT", dmt)

    workspace = tmp_path / "ws"
    sources = workspace / "sources"
    sources.mkdir(parents=True)

    toml_text = (
        "[model]\n"
        "provider = " + '"none"' + "\n"
        "\n"
        "[output]\n"
        "target = " + '"duckdb"' + "\n"
        "duckdb_path = " + '"factpull.duckdb"' + "\n"
    )
    (workspace / "factpull.toml").write_text(toml_text, encoding="utf-8")

    customers = [
        ["101", "Ada Lovelace", "ada@example.com"],
        ["102", "Grace Hopper", "grace@example.com"],
        ["103", "Alan Turing", "alan@example.com"],
        ["104", "Edsger Dijkstra", "edsger@example.com"],
        ["105", "Barbara Liskov", "barbara@example.com"],
        ["106", "Donald Knuth", "donald@example.com"],
    ]
    orders = [
        ["5001", "101", "19.99"],
        ["5002", "102", "250.00"],
        ["5003", "101", "7.50"],
        ["5004", "103", "42.10"],
        ["5005", "104", "13.37"],
        ["5006", "105", "99.95"],
        ["5007", "102", "5.25"],
        ["5008", "103", "61.00"],
    ]
    _write_csv(sources / "customers.csv", ["customer_id", "name", "email"], customers)
    _write_csv(sources / "orders.csv", ["order_id", "customer_id", "total"], orders)

    customer_ids = {r[0] for r in customers}
    assert all(r[1] in customer_ids for r in orders)

    repo_root = tmp_path / "repo"
    repo_root.mkdir()
    monkeypatch.chdir(workspace)

    code = build_task.main(["build", "--workspace", str(workspace)], repo_root=str(repo_root))
    captured = capsys.readouterr()
    assert code == 0, "build failed: stdout=" + repr(captured.out) + " stderr=" + repr(captured.err)

    model_dir = workspace / "model"
    model_file = model_dir / "models" / "factpull.yml"
    assert model_file.is_file()
    with open(model_file, encoding="utf-8") as f:
        doc = yaml.safe_load(f)

    entities = doc["entities"]
    by_name = {e["name"]: e for e in entities}
    assert "customers" in by_name, "entities: " + repr(list(by_name))
    assert "orders" in by_name, "entities: " + repr(list(by_name))

    fks = by_name["orders"].get("foreign_keys")
    assert isinstance(fks, list), "orders has no foreign_keys: " + repr(by_name["orders"])
    assert len(fks) == 1, repr(fks)
    fk = fks[0]
    assert fk["columns"] == ["customer_id"]
    assert fk["references"] == "ref('customers')"
    assert fk["referenced_columns"] == ["customer_id"]

    result = subprocess.run(
        [dmt, "test"],
        cwd=str(model_dir),
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        env=dict(os.environ),
        timeout=600,
    )
    assert result.returncode == 0, (
        "dmt test failed: stdout=" + repr(result.stdout) + " stderr=" + repr(result.stderr)
    )
    assert "0 failed, 0 errored" in result.stdout, repr(result.stdout)