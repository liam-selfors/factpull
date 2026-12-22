# hotdocs-criterion: sha256:64cacf002f9232a4733c1eeb78e119ba795430b9b7fd0c2fbcf97fb4da0859df
import os
import subprocess
import sys
from pathlib import Path

import yaml

import build_task


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _tool_root():
    gen = next(p for p in Path(build_task.__file__).resolve().parents if p.name == "gen")
    return str(gen.parent)


def _real_dmt():
    path = os.path.join(os.path.dirname(sys.executable), "dmt")
    assert os.path.isfile(path), "real dmt command not found at " + repr(path)
    assert os.access(path, os.X_OK), "real dmt command not executable at " + repr(path)
    return path


def _make_workspace(ws):
    ws.mkdir(parents=True, exist_ok=True)
    toml = (
        "[model]\n"
        "provider = " + '"none"' + "\n"
        "\n"
        "[output]\n"
        "target = " + '"duckdb"' + "\n"
        "duckdb_path = " + '"factpull.duckdb"' + "\n"
    )
    (ws / "factpull.toml").write_text(toml, encoding="utf-8")
    sources = ws / "sources"
    sources.mkdir()
    customers = (
        "customer_id,name,email\n"
        "1,Ada Lovelace,ada@example.com\n"
        "2,Grace Hopper,grace@example.com\n"
        "3,Alan Turing,alan@example.com\n"
        "4,Edsger Dijkstra,edsger@example.com\n"
    )
    orders = (
        "order_id,customer_id,total\n"
        "101,1,10.50\n"
        "102,2,20.00\n"
        "103,3,7.25\n"
        "104,1,99.99\n"
        "105,2,5.00\n"
    )
    (sources / "customers.csv").write_text(customers, encoding="utf-8")
    (sources / "orders.csv").write_text(orders, encoding="utf-8")


def test_cs_model_001_build_with_real_dmt(tmp_path, monkeypatch, capsys):
    dmt = _real_dmt()
    monkeypatch.setenv("FACTPULL_DMT", dmt)

    ws = tmp_path / "ws"
    _make_workspace(ws)

    code = build_task.main(["build", "--workspace", str(ws)], repo_root=_tool_root())
    out = capsys.readouterr()
    assert code == 0, "build failed: stdout=" + out.out + " stderr=" + out.err

    model_file = ws / "model" / "models" / "factpull.yml"
    assert model_file.is_file()
    doc = yaml.safe_load(model_file.read_text(encoding="utf-8"))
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

    proc = subprocess.run(
        [dmt, "test"],
        cwd=str(ws / "model"),
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=600,
    )
    assert proc.returncode == 0, "dmt test failed: stdout=" + proc.stdout + " stderr=" + proc.stderr
    assert "0 failed, 0 errored" in proc.stdout