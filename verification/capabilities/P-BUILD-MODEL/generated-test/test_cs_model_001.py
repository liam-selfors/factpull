# hotdocs-criterion: sha256:8a72fe4f77c6483d8ce7693701fe777c2d55b8f48483a06895447e8781a68211
"""CS-MODEL-001: factpull build with the real dmt writes a model whose
orders entity has a foreign key to customers, and dmt's tests pass."""

import csv
import os
import subprocess
import sys
from pathlib import Path

import yaml

import build_task


def _repo_root():
    here = Path(build_task.__file__).resolve()
    for parent in here.parents:
        if parent.name == "gen":
            return str(parent.parent)
    return "."


def _real_dmt():
    # The file "dmt" in the folder of the running Python interpreter,
    # links not resolved. When missing, the test fails; it is not skipped.
    path = os.path.join(os.path.dirname(sys.executable), "dmt")
    assert os.path.isfile(path), "real dmt command not found at " + repr(path)
    assert os.access(path, os.X_OK), "real dmt command not executable at " + repr(path)
    return path


def _write_csv(path, header, rows):
    with open(path, "w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow(header)
        for row in rows:
            writer.writerow(row)


def _make_workspace(tmp_path):
    ws = tmp_path / "ws"
    sources = ws / "sources"
    sources.mkdir(parents=True)
    toml = (
        "[model]\n"
        "provider = \"none\"\n"
        "\n"
        "[output]\n"
        "target = \"duckdb\"\n"
        "duckdb_path = \"factpull.duckdb\"\n"
    )
    (ws / "factpull.toml").write_text(toml, encoding="utf-8")
    _write_csv(
        sources / "customers.csv",
        ["customer_id", "name", "email"],
        [
            ["101", "Ada Lovelace", "ada@example.com"],
            ["102", "Grace Hopper", "grace@example.com"],
            ["103", "Alan Turing", "alan@example.com"],
            ["104", "Edsger Dijkstra", "edsger@example.com"],
        ],
    )
    _write_csv(
        sources / "orders.csv",
        ["order_id", "customer_id", "total"],
        [
            ["1", "101", "19.99"],
            ["2", "101", "5.50"],
            ["3", "102", "100.00"],
            ["4", "103", "42.10"],
            ["5", "103", "7.25"],
        ],
    )
    return ws


def test_cs_model_001_build_with_real_dmt_infers_foreign_key(tmp_path, monkeypatch, capsys):
    dmt = _real_dmt()
    monkeypatch.setenv("FACTPULL_DMT", dmt)

    ws = _make_workspace(tmp_path)
    monkeypatch.chdir(ws)

    code = build_task.main(["build", "--workspace", str(ws)], repo_root=_repo_root())
    captured = capsys.readouterr()
    assert code == 0, "build exited " + repr(code) + "\nstdout:\n" + captured.out + "\nstderr:\n" + captured.err

    model_file = ws / "model" / "models" / "factpull.yml"
    assert model_file.is_file(), "missing " + str(model_file)
    with open(model_file, encoding="utf-8") as f:
        doc = yaml.safe_load(f)

    assert isinstance(doc, dict)
    entities = doc.get("entities")
    assert isinstance(entities, list)
    by_name = {e.get("name"): e for e in entities if isinstance(e, dict)}
    assert "customers" in by_name, "entities: " + repr(list(by_name))
    assert "orders" in by_name, "entities: " + repr(list(by_name))

    orders = by_name["orders"]
    fks = orders.get("foreign_keys")
    assert isinstance(fks, list), "orders has no foreign_keys: " + repr(orders)
    assert len(fks) == 1, "orders foreign_keys: " + repr(fks)
    fk = fks[0]
    assert fk.get("columns") == ["customer_id"]
    assert fk.get("references") == "ref('customers')"
    assert fk.get("referenced_columns") == ["customer_id"]

    result = subprocess.run(
        [dmt, "test"],
        cwd=str(ws / "model"),
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=600,
    )
    assert result.returncode == 0, (
        "dmt test exited " + repr(result.returncode)
        + "\nstdout:\n" + result.stdout + "\nstderr:\n" + result.stderr
    )
    assert "0 failed, 0 errored" in result.stdout, (
        "stdout:\n" + result.stdout + "\nstderr:\n" + result.stderr
    )