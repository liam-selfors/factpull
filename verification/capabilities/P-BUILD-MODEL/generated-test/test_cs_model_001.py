# hotdocs-criterion: sha256:e0c7daa8203d8dbf3b55b47784c5d37b5e9a55ace801d0684329cc1a7eccb6df
"""CS-MODEL-001: factpull build with the real dmt writes a model with the
orders -> customers foreign key, and dmt's tests pass on the loaded data."""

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
    assert os.path.isfile(path), "real dmt not found at " + repr(path)
    assert os.access(path, os.X_OK), "real dmt at " + repr(path) + " is not executable"
    return path


def test_cs_model_001_build_with_real_dmt(tmp_path, monkeypatch, capsys):
    dmt = _real_dmt()
    monkeypatch.setenv("FACTPULL_DMT", dmt)

    workspace = tmp_path / "ws"
    workspace.mkdir()
    sources = workspace / "sources"
    sources.mkdir()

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
    (workspace / "factpull.toml").write_text(toml_text, encoding="utf-8")

    (sources / "customers.csv").write_text(
        "customer_id,name,email\n"
        "1,Alice Adams,alice@example.com\n"
        "2,Bob Brown,bob@example.com\n"
        "3,Carol Clark,carol@example.com\n"
        "4,Dan Davis,dan@example.com\n",
        encoding="utf-8",
    )
    (sources / "orders.csv").write_text(
        "order_id,customer_id,total\n"
        "101,1,10.50\n"
        "102,2,20.00\n"
        "103,1,7.25\n"
        "104,3,99.99\n"
        "105,2,15.00\n"
        "106,4,3.10\n",
        encoding="utf-8",
    )

    monkeypatch.chdir(workspace)
    rc = build_task.main(["build", "--workspace", str(workspace)], repo_root=_tool_root())
    captured = capsys.readouterr()
    assert rc == 0, "build failed: stdout=" + repr(captured.out) + " stderr=" + repr(captured.err)

    model_file = workspace / "model" / "models" / "factpull.yml"
    assert model_file.is_file(), "missing " + repr(str(model_file))
    with open(model_file, "r", encoding="utf-8") as fh:
        doc = yaml.safe_load(fh)

    entities = doc["entities"]
    assert isinstance(entities, list)
    by_name = {e["name"]: e for e in entities}
    assert "customers" in by_name, "entities: " + repr(list(by_name))
    assert "orders" in by_name, "entities: " + repr(list(by_name))

    fks = by_name["orders"].get("foreign_keys")
    assert isinstance(fks, list) and len(fks) == 1, "orders foreign_keys: " + repr(fks)
    fk = fks[0]
    assert fk["columns"] == ["customer_id"]
    assert fk["references"] == "ref('customers')"
    assert fk["referenced_columns"] == ["customer_id"]

    result = subprocess.run(
        [dmt, "test"],
        cwd=str(workspace / "model"),
        capture_output=True,
        text=True,
        timeout=600,
    )
    assert result.returncode == 0, (
        "dmt test exit " + repr(result.returncode)
        + " stdout=" + repr(result.stdout) + " stderr=" + repr(result.stderr)
    )
    assert "0 failed, 0 errored" in result.stdout, (
        "stdout=" + repr(result.stdout) + " stderr=" + repr(result.stderr)
    )