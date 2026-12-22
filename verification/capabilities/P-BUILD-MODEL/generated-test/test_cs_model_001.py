# hotdocs-criterion: sha256:90d079b6e1c08e68905df6cc306c830a588f19fb5f9bde48c4c97c049aa05ba6
"""CS-MODEL-001: factpull build with the real dmt models customers and orders
with a foreign key from orders.customer_id to customers.customer_id, and
dmt test passes on the built project."""

import os
import subprocess
import sys
from pathlib import Path

import yaml

import build_task


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _tool_root():
    for p in Path(build_task.__file__).resolve().parents:
        if p.name == "gen":
            return str(p.parent)
    return "."


def _real_dmt():
    # The file "dmt" in the folder of the running interpreter, links not resolved.
    path = os.path.join(os.path.dirname(sys.executable), "dmt")
    assert os.path.isfile(path), "the real dmt command is missing: " + path
    assert os.access(path, os.X_OK), "the real dmt command is not executable: " + path
    return path


def test_cs_model_001_build_models_foreign_key_and_dmt_test_passes(tmp_path, monkeypatch, capsys):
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

    customers = (
        "customer_id,name,email\n"
        "1,Ada Lovelace,ada@example.com\n"
        "2,Grace Hopper,grace@example.com\n"
        "3,Alan Turing,alan@example.com\n"
        "4,Edsger Dijkstra,edsger@example.com\n"
        "5,Barbara Liskov,barbara@example.com\n"
    )
    orders = (
        "order_id,customer_id,total\n"
        "101,1,10.50\n"
        "102,2,20.00\n"
        "103,2,7.25\n"
        "104,3,99.99\n"
        "105,5,1.00\n"
    )
    (sources / "customers.csv").write_text(customers, encoding="utf-8")
    (sources / "orders.csv").write_text(orders, encoding="utf-8")

    monkeypatch.chdir(ws)
    code = build_task.main(["build", "--workspace", str(ws)], repo_root=_tool_root())
    out = capsys.readouterr()
    assert code == 0, "build failed: stdout=" + repr(out.out) + " stderr=" + repr(out.err)

    model_file = ws / "model" / "models" / "factpull.yml"
    assert model_file.is_file(), "missing " + str(model_file)
    with open(model_file, encoding="utf-8") as fh:
        doc = yaml.safe_load(fh)

    assert isinstance(doc, dict)
    entities = doc["entities"]
    assert isinstance(entities, list)
    by_name = {e["name"]: e for e in entities}
    assert "customers" in by_name, list(by_name)
    assert "orders" in by_name, list(by_name)

    fks = by_name["orders"].get("foreign_keys")
    assert isinstance(fks, list), by_name["orders"]
    assert len(fks) == 1, fks
    fk = fks[0]
    assert fk["columns"] == ["customer_id"]
    assert fk["references"] == "ref('customers')"
    assert fk["referenced_columns"] == ["customer_id"]

    result = subprocess.run(
        [dmt, "test"],
        cwd=str(ws / "model"),
        capture_output=True,
        text=True,
        timeout=600,
    )
    combined = result.stdout + "\n" + result.stderr
    assert result.returncode == 0, "dmt test failed: " + combined
    assert "0 failed, 0 errored" in combined, combined