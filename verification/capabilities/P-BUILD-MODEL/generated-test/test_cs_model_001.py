# hotdocs-criterion: sha256:ddbc338019a547da20a6ebcff613438cf393fb3fa6d4c37fe6bf8896b79a42ed
"""CS-MODEL-001: a tables-only build with the real dmt yields a model with
the orders -> customers foreign key, and dmt's own tests pass on it."""

import os
import subprocess
import sys
from pathlib import Path

import build_task
import yaml


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _tool_root():
    gen = next(p for p in Path(build_task.__file__).resolve().parents if p.name == "gen")
    return str(gen.parent)


def _real_dmt():
    path = os.path.join(os.path.dirname(sys.executable), "dmt")
    assert os.path.isfile(path), "real dmt not found at " + path + " (the test fails, it is not skipped)"
    assert os.access(path, os.X_OK), "real dmt at " + path + " is not executable"
    return path


def _write_workspace(ws: Path):
    ws.mkdir(parents=True, exist_ok=True)
    toml = (
        "[model]\n"
        + "provider = " + '"none"' + "\n"
        + "\n"
        + "[output]\n"
        + "target = " + '"duckdb"' + "\n"
        + "duckdb_path = " + '"factpull.duckdb"' + "\n"
    )
    (ws / "factpull.toml").write_text(toml, encoding="utf-8")
    sources = ws / "sources"
    sources.mkdir()
    (sources / "customers.csv").write_text(
        "customer_id,name,email\n"
        "1,Ada Lovelace,ada@example.com\n"
        "2,Grace Hopper,grace@example.com\n"
        "3,Alan Turing,alan@example.com\n"
        "4,Edsger Dijkstra,edsger@example.com\n"
        "5,Barbara Liskov,barbara@example.com\n",
        encoding="utf-8",
    )
    (sources / "orders.csv").write_text(
        "order_id,customer_id,total\n"
        "101,1,10.50\n"
        "102,2,20.00\n"
        "103,1,7.25\n"
        "104,3,99.99\n"
        "105,2,15.00\n"
        "106,4,3.10\n"
        "107,1,42.00\n"
        "108,5,8.80\n",
        encoding="utf-8",
    )


def test_cs_model_001_build_with_real_dmt_models_foreign_key(tmp_path, monkeypatch, capsys):
    dmt = _real_dmt()
    monkeypatch.setenv("FACTPULL_DMT", dmt)

    ws = tmp_path / "ws"
    _write_workspace(ws)
    monkeypatch.chdir(ws)

    code = build_task.main(["build", "--workspace", str(ws)], repo_root=_tool_root())
    out = capsys.readouterr()
    assert code == 0, "build exited " + repr(code) + "\nstdout:\n" + out.out + "\nstderr:\n" + out.err

    model_file = ws / "model" / "models" / "factpull.yml"
    assert model_file.is_file(), "missing " + str(model_file)
    with open(model_file, encoding="utf-8") as fh:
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

    model_dir = ws / "model"
    result = subprocess.run(
        [dmt, "test"],
        cwd=str(model_dir),
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=600,
    )
    printed = result.stdout + "\n" + result.stderr
    assert result.returncode == 0, (
        "dmt test exited " + repr(result.returncode) + "\nstdout:\n" + result.stdout + "\nstderr:\n" + result.stderr
    )
    assert "0 failed, 0 errored" in printed, "dmt test output:\n" + printed