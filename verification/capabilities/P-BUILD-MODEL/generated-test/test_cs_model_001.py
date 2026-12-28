# hotdocs-criterion: sha256:6ba8b584fbd0ec3a506c08d9bc6f39c2c7e2b82f1fb5c56346c019a4b4c72f30
"""CS-MODEL-001: factpull build with the real dmt models a foreign key and
dmt's integrity tests pass on the loaded data."""

import os
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

import build_task


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _tool_root():
    gen = next(p for p in Path(build_task.__file__).resolve().parents if p.name == "gen")
    return str(gen.parent)


def _real_dmt():
    # The file "dmt" in the folder of the running interpreter, links not resolved.
    path = os.path.join(os.path.dirname(sys.executable), "dmt")
    if not os.path.isfile(path):
        pytest.fail("the real dmt command is missing: no file " + repr(path))
    return path


def _make_workspace(tmp_path):
    ws = tmp_path / "ws"
    sources = ws / "sources"
    sources.mkdir(parents=True)
    toml_text = (
        "[sources]\n"
        "paths = [" + '"sources"' + "]\n"
        "\n"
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
        "1,Alice Andersen,alice@example.com\n"
        "2,Bob Brown,bob@example.com\n"
        "3,Carol Clark,carol@example.com\n"
        "4,Dan Dawson,dan@example.com\n"
        "5,Eve Evans,eve@example.com\n"
    )
    (sources / "customers.csv").write_text(customers, encoding="utf-8")
    orders = (
        "order_id,customer_id,total\n"
        "101,1,10.50\n"
        "102,2,20.00\n"
        "103,1,5.25\n"
        "104,3,99.99\n"
        "105,4,12.00\n"
        "106,2,7.75\n"
    )
    (sources / "orders.csv").write_text(orders, encoding="utf-8")
    return ws


def test_cs_model_001_build_models_foreign_key_and_dmt_tests_pass(tmp_path, monkeypatch, capsys):
    dmt = _real_dmt()
    ws = _make_workspace(tmp_path)

    monkeypatch.setenv("FACTPULL_DMT", dmt)
    monkeypatch.delenv("FACTPULL_PG_PASSWORD", raising=False)
    monkeypatch.chdir(ws)

    code = build_task.main(["build", "--workspace", str(ws)], repo_root=_tool_root())
    out, err = capsys.readouterr()
    assert code == 0, "build exited " + repr(code) + "\nstdout:\n" + out + "\nstderr:\n" + err

    model_file = ws / "model" / "models" / "factpull.yml"
    assert model_file.is_file(), "no " + str(model_file)
    with open(model_file, encoding="utf-8") as fh:
        doc = yaml.safe_load(fh)

    entities = doc["entities"]
    assert isinstance(entities, list)
    by_name = {e["name"]: e for e in entities}
    assert "customers" in by_name, "entities: " + repr(list(by_name))
    assert "orders" in by_name, "entities: " + repr(list(by_name))

    fks = by_name["orders"].get("foreign_keys")
    assert isinstance(fks, list), "orders has no foreign_keys: " + repr(by_name["orders"])
    assert len(fks) == 1, "orders foreign_keys: " + repr(fks)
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
    assert result.returncode == 0, (
        "dmt test exited " + repr(result.returncode) + "\nstdout:\n" + result.stdout
        + "\nstderr:\n" + result.stderr
    )
    assert "0 failed, 0 errored" in combined, combined