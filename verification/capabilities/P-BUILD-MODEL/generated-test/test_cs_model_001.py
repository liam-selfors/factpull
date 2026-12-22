# hotdocs-criterion: sha256:31b86713d9a0bcfe3b2c9192335a22d5c2c73c16ba152bd79cec925bd971d100
import csv
import os
import subprocess
import sys
from pathlib import Path

import build_task


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _real_dmt():
    path = os.path.join(os.path.dirname(sys.executable), "dmt")
    assert os.path.isfile(path), "the real dmt command is missing at " + path
    assert os.access(path, os.X_OK), "the real dmt command is not executable: " + path
    return path


def _tool_root():
    gen = next(p for p in Path(build_task.__file__).resolve().parents if p.name == "gen")
    return str(gen.parent)


def _write_csv(path, header, rows):
    with open(path, "w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow(header)
        for row in rows:
            writer.writerow(row)


def test_cs_model_001_build_with_real_dmt_models_foreign_key_and_tests_pass(tmp_path, monkeypatch):
    dmt = _real_dmt()
    monkeypatch.setenv("FACTPULL_DMT", dmt)

    ws = tmp_path / "ws"
    sources = ws / "sources"
    sources.mkdir(parents=True)

    toml_text = (
        "[model]\n"
        "provider = " + '"none"' + "\n"
        "\n"
        "[output]\n"
        "target = " + '"duckdb"' + "\n"
        "duckdb_path = " + '"factpull.duckdb"' + "\n"
    )
    (ws / "factpull.toml").write_text(toml_text, encoding="utf-8")

    customers = [
        ["1", "Alice Anders", "alice@example.com"],
        ["2", "Bob Brown", "bob@example.com"],
        ["3", "Carol Clark", "carol@example.com"],
        ["4", "Dan Dunn", "dan@example.com"],
        ["5", "Eve Evans", "eve@example.com"],
    ]
    orders = [
        ["101", "1", "10.50"],
        ["102", "2", "20.00"],
        ["103", "1", "5.25"],
        ["104", "3", "99.99"],
        ["105", "5", "12.00"],
        ["106", "4", "7.75"],
        ["107", "2", "3.10"],
        ["108", "5", "42.00"],
    ]
    _write_csv(sources / "customers.csv", ["customer_id", "name", "email"], customers)
    _write_csv(sources / "orders.csv", ["order_id", "customer_id", "total"], orders)

    monkeypatch.chdir(ws)
    code = build_task.main(["build", "--workspace", str(ws)], repo_root=_tool_root())
    assert code == 0

    model_file = ws / "model" / "models" / "factpull.yml"
    assert model_file.is_file()

    import yaml  # needed by the criterion: read with yaml.safe_load

    doc = yaml.safe_load(model_file.read_text(encoding="utf-8"))
    entities = doc["entities"]
    by_name = {e["name"]: e for e in entities}
    assert "customers" in by_name
    assert "orders" in by_name

    fks = by_name["orders"].get("foreign_keys")
    assert isinstance(fks, list)
    assert len(fks) == 1
    fk = fks[0]
    assert fk["columns"] == ["customer_id"]
    assert fk["references"] == "ref('customers')"
    assert fk["referenced_columns"] == ["customer_id"]

    result = subprocess.run(
        [dmt, "test"],
        cwd=str(ws / "model"),
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=600,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    assert "0 failed, 0 errored" in result.stdout, result.stdout + result.stderr