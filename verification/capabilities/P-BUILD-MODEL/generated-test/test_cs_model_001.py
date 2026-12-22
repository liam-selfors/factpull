# hotdocs-criterion: sha256:1ffb816dde42428ec336fe97170037f9f1a743e4cfac038ffb24eb4844597b93
import csv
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
    path = os.path.join(os.path.dirname(sys.executable), "dmt")
    if not os.path.isfile(path):
        pytest.fail("real dmt command not found at " + path)
    return path


def _write_csv(path, header, rows):
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(header)
        for r in rows:
            w.writerow(r)


def test_cs_model_001_build_with_real_dmt(tmp_path, monkeypatch, capsys):
    dmt = _real_dmt()
    monkeypatch.setenv("FACTPULL_DMT", dmt)

    ws = tmp_path / "ws"
    ws.mkdir()
    sources = ws / "sources"
    sources.mkdir()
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
    (ws / "factpull.toml").write_text(toml, encoding="utf-8")

    _write_csv(
        sources / "customers.csv",
        ["customer_id", "name", "email"],
        [
            ["1", "Ada Lovelace", "ada@example.com"],
            ["2", "Grace Hopper", "grace@example.com"],
            ["3", "Alan Turing", "alan@example.com"],
        ],
    )
    _write_csv(
        sources / "orders.csv",
        ["order_id", "customer_id", "total"],
        [
            ["10", "1", "12.50"],
            ["11", "2", "7.25"],
            ["12", "1", "99.00"],
            ["13", "3", "3.10"],
        ],
    )

    monkeypatch.chdir(ws)
    code = build_task.main(["build", "--workspace", str(ws)], repo_root=_tool_root())
    captured = capsys.readouterr()
    assert code == 0, "stdout:\n" + captured.out + "\nstderr:\n" + captured.err

    model_dir = ws / "model"
    model_file = model_dir / "models" / "factpull.yml"
    assert model_file.is_file()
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
        cwd=str(model_dir),
        capture_output=True,
        text=True,
        timeout=600,
    )
    assert result.returncode == 0, "stdout:\n" + result.stdout + "\nstderr:\n" + result.stderr
    assert "0 failed, 0 errored" in result.stdout, result.stdout