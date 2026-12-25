# hotdocs-criterion: sha256:aad2efbf0130da89096d136256310f702286810347fe29415e88816aa1fe9525
import os
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

import build_task


def _tool_root():
    gen = next(p for p in Path(build_task.__file__).resolve().parents if p.name == "gen")
    return str(gen.parent)


def _real_dmt():
    path = os.path.join(os.path.dirname(sys.executable), "dmt")
    if not os.path.isfile(path):
        pytest.fail("the real dmt command is missing: no file " + repr(path))
    return path


def _write_workspace(ws):
    (ws / "sources").mkdir(parents=True)
    toml = (
        "[sources]\n"
        + "paths = [" + '"sources"' + "]\n"
        + "\n"
        + "[model]\n"
        + "provider = " + '"none"' + "\n"
        + "\n"
        + "[output]\n"
        + "target = " + '"duckdb"' + "\n"
        + "duckdb_path = " + '"factpull.duckdb"' + "\n"
    )
    (ws / "factpull.toml").write_text(toml, encoding="utf-8")
    customers = (
        "customer_id,name,email\n"
        + "1,Alice Smith,alice@example.com\n"
        + "2,Bob Jones,bob@example.com\n"
        + "3,Carol White,carol@example.com\n"
        + "4,Dan Brown,dan@example.com\n"
    )
    orders = (
        "order_id,customer_id,total\n"
        + "1001,1,10.50\n"
        + "1002,2,20.25\n"
        + "1003,1,30.75\n"
        + "1004,3,40.00\n"
        + "1005,2,55.10\n"
    )
    (ws / "sources" / "customers.csv").write_text(customers, encoding="utf-8")
    (ws / "sources" / "orders.csv").write_text(orders, encoding="utf-8")


def _get(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def test_cs_model_001_build_with_real_dmt(tmp_path, monkeypatch, capsys):
    dmt = _real_dmt()
    ws = tmp_path / "ws"
    _write_workspace(ws)

    monkeypatch.setenv("FACTPULL_DMT", dmt)
    monkeypatch.chdir(ws)

    code = build_task.main(["build", "--workspace", str(ws)], repo_root=_tool_root())
    captured = capsys.readouterr()
    assert code == 0, "build failed:\nstdout:\n" + captured.out + "\nstderr:\n" + captured.err

    model_file = ws / "model" / "models" / "factpull.yml"
    assert model_file.is_file()
    with open(model_file, encoding="utf-8") as fh:
        doc = yaml.safe_load(fh)

    entities = doc["entities"]
    by_name = {e["name"]: e for e in entities}
    assert "customers" in by_name
    assert "orders" in by_name

    orders = by_name["orders"]
    fks = orders.get("foreign_keys")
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
    )
    assert result.returncode == 0, "dmt test failed:\n" + result.stdout + "\n" + result.stderr
    assert "0 failed, 0 errored" in result.stdout + result.stderr