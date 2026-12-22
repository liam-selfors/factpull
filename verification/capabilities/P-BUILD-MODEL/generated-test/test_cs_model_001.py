# hotdocs-criterion: sha256:41263d1f761edf9288c65237fc9e0db056b71779369921576368e49d93c73db8
"""CS-MODEL-001: factpull build infers a foreign key and the real dmt's tests pass."""

import os
import subprocess
import sys
from pathlib import Path

import pytest

import build_task


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _tool_root():
    gen = next(p for p in Path(build_task.__file__).resolve().parents if p.name == "gen")
    return str(gen.parent)


def _real_dmt():
    path = os.path.join(os.path.dirname(sys.executable), "dmt")
    if not os.path.isfile(path):
        pytest.fail("the real dmt command is missing: " + path)
    return path


def _write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def test_cs_model_001_build_with_real_dmt(tmp_path, monkeypatch, capsys):
    dmt = _real_dmt()
    monkeypatch.setenv("FACTPULL_DMT", dmt)

    ws = tmp_path / "ws"
    ws.mkdir()
    _write(
        ws / "factpull.toml",
        "[model]\n"
        + "provider = " + '"none"' + "\n"
        + "\n"
        + "[output]\n"
        + "target = " + '"duckdb"' + "\n"
        + "duckdb_path = " + '"factpull.duckdb"' + "\n",
    )
    _write(
        ws / "sources" / "customers.csv",
        "customer_id,name,email\n"
        "1,Ann,ann@example.com\n"
        "2,Bob,bob@example.com\n"
        "3,Cy,cy@example.com\n"
        "4,Dee,dee@example.com\n",
    )
    _write(
        ws / "sources" / "orders.csv",
        "order_id,customer_id,total\n"
        "10,1,9.50\n"
        "11,2,20.00\n"
        "12,1,5.25\n"
        "13,3,7.00\n",
    )

    code = build_task.main(["build", "--workspace", str(ws)], repo_root=_tool_root())
    captured = capsys.readouterr()
    assert code == 0, "stdout:\n" + captured.out + "\nstderr:\n" + captured.err

    import yaml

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

    result = subprocess.run(
        [dmt, "test"],
        cwd=str(ws / "model"),
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=600,
    )
    assert result.returncode == 0, "stdout:\n" + result.stdout + "\nstderr:\n" + result.stderr
    assert "0 failed, 0 errored" in result.stdout, (
        "stdout:\n" + result.stdout + "\nstderr:\n" + result.stderr
    )