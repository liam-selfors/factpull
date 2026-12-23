# hotdocs-criterion: sha256:30b4e653e02fd68e594b4bd0042bef445eeb7c88999ba7a90aa77a5ab2c9ca83
import os
import subprocess
import sys

import pytest

import build_task


def _real_dmt():
    path = os.path.join(os.path.dirname(sys.executable), "dmt")
    if not os.path.isfile(path):
        pytest.fail("the real dmt command is missing: " + path)
    return path


def _write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="") as f:
        f.write(text)


def test_cs_model_001_build_with_real_dmt(tmp_path, monkeypatch):
    dmt = _real_dmt()
    monkeypatch.setenv("FACTPULL_DMT", dmt)

    ws = tmp_path / "ws"
    ws.mkdir()
    repo_root = tmp_path / "repo"
    repo_root.mkdir()

    _write(
        str(ws / "factpull.toml"),
        "[model]\n"
        + "provider = " + '"none"' + "\n"
        + "\n"
        + "[output]\n"
        + "target = " + '"duckdb"' + "\n"
        + "duckdb_path = " + '"factpull.duckdb"' + "\n",
    )
    _write(
        str(ws / "sources" / "customers.csv"),
        "customer_id,name,email\n"
        "1,Ada Lovelace,ada@example.com\n"
        "2,Grace Hopper,grace@example.com\n"
        "3,Alan Turing,alan@example.com\n",
    )
    _write(
        str(ws / "sources" / "orders.csv"),
        "order_id,customer_id,total\n"
        "100,1,10.50\n"
        "101,2,20.00\n"
        "102,1,5.25\n"
        "103,3,7.75\n",
    )

    monkeypatch.chdir(str(ws))
    code = build_task.main(["build", "--workspace", str(ws)], repo_root=str(repo_root))
    assert code == 0

    import yaml

    model_file = ws / "model" / "models" / "factpull.yml"
    assert model_file.is_file()
    with open(str(model_file), encoding="utf-8") as f:
        doc = yaml.safe_load(f)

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
    output = result.stdout + "\n" + result.stderr
    assert result.returncode == 0, output
    assert "0 failed, 0 errored" in output, output