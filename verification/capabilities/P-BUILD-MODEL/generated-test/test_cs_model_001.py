# hotdocs-criterion: sha256:560ccfda8f7c2003413f982778c590af18ff8edb79426da1fdb00295586c7942
"""CS-MODEL-001: factpull build infers a model with a foreign key, and the
real dmt's tests pass on the built project."""

import os
import subprocess
import sys
from pathlib import Path

import pytest

import build_task


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _tool_root():
    gen = next(
        p for p in Path(build_task.__file__).resolve().parents if p.name == "gen"
    )
    return str(gen.parent)


def _real_dmt():
    path = os.path.join(os.path.dirname(sys.executable), "dmt")
    if not os.path.isfile(path):
        pytest.fail("the real dmt command is missing: " + repr(path))
    return path


def _write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def test_cs_model_001_build_with_real_dmt(tmp_path, monkeypatch, capsys):
    import yaml

    dmt = _real_dmt()
    monkeypatch.setenv("FACTPULL_DMT", dmt)

    ws = tmp_path / "ws"
    ws.mkdir()
    toml = (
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
    _write(ws / "factpull.toml", toml)
    _write(
        ws / "sources" / "customers.csv",
        "customer_id,name,email\n"
        "1,Alice Smith,alice@example.com\n"
        "2,Bob Jones,bob@example.com\n"
        "3,Carol White,carol@example.com\n",
    )
    _write(
        ws / "sources" / "orders.csv",
        "order_id,customer_id,total\n"
        "101,1,10.50\n"
        "102,2,20.00\n"
        "103,1,5.25\n"
        "104,3,7.75\n",
    )

    monkeypatch.chdir(ws)
    code = build_task.main(
        ["build", "--workspace", str(ws)], repo_root=_tool_root()
    )
    out = capsys.readouterr()
    assert code == 0, "stdout:\n" + out.out + "\nstderr:\n" + out.err

    model_file = ws / "model" / "models" / "factpull.yml"
    assert model_file.is_file()
    with open(model_file, encoding="utf-8") as fh:
        doc = yaml.safe_load(fh)
    entities = doc["entities"]
    assert isinstance(entities, list)
    by_name = {e["name"]: e for e in entities}
    assert "customers" in by_name, list(by_name)
    assert "orders" in by_name, list(by_name)

    fks = by_name["orders"].get("foreign_keys")
    assert isinstance(fks, list) and len(fks) == 1, fks
    fk = fks[0]
    assert fk["columns"] == ["customer_id"]
    assert fk["references"] == "ref('customers')"
    assert fk["referenced_columns"] == ["customer_id"]

    proc = subprocess.run(
        [dmt, "test"],
        cwd=str(ws / "model"),
        capture_output=True,
        text=True,
        timeout=600,
    )
    assert proc.returncode == 0, (
        "stdout:\n" + proc.stdout + "\nstderr:\n" + proc.stderr
    )
    assert "0 failed, 0 errored" in proc.stdout, (
        "stdout:\n" + proc.stdout + "\nstderr:\n" + proc.stderr
    )