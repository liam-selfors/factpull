# hotdocs-criterion: sha256:90a34fae1f107419a2981fc5e602e20b833f10733aaaa017ac626c318575213c
import os
import subprocess
import sys
from pathlib import Path

import pytest

import build_task


def _repo_root():
    gen = next(p for p in Path(build_task.__file__).resolve().parents if p.name == "gen")
    return str(gen.parent)


def _real_dmt():
    # The file "dmt" in the folder of the running Python interpreter, links not resolved.
    path = os.path.join(os.path.dirname(sys.executable), "dmt")
    if not os.path.isfile(path):
        pytest.fail("the real dmt command is missing: no file " + repr(path))
    return path


def _write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="") as f:
        f.write(text)


def _field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def test_cs_model_001_build_with_real_dmt_gives_foreign_key_and_passing_tests(tmp_path, monkeypatch, capsys):
    dmt = _real_dmt()
    monkeypatch.setenv("FACTPULL_DMT", dmt)

    ws = tmp_path / "ws"
    ws.mkdir()
    _write(
        ws / "factpull.toml",
        "[model]\n"
        + "provider = \"none\"\n"
        + "\n"
        + "[output]\n"
        + "target = \"duckdb\"\n"
        + "duckdb_path = \"factpull.duckdb\"\n",
    )
    _write(
        ws / "sources" / "customers.csv",
        "customer_id,name,email\n"
        + "1,Ada Lovelace,ada@example.com\n"
        + "2,Alan Turing,alan@example.com\n"
        + "3,Grace Hopper,grace@example.com\n"
        + "4,Edsger Dijkstra,edsger@example.com\n",
    )
    _write(
        ws / "sources" / "orders.csv",
        "order_id,customer_id,total\n"
        + "101,1,10.50\n"
        + "102,2,20.00\n"
        + "103,1,7.25\n"
        + "104,3,99.99\n"
        + "105,2,15.00\n"
        + "106,3,3.10\n",
    )

    monkeypatch.chdir(ws)
    code = build_task.main(["build", "--workspace", str(ws)], repo_root=_repo_root())
    out = capsys.readouterr()
    assert code == 0, "factpull build exited " + repr(code) + "\nstdout:\n" + out.out + "\nstderr:\n" + out.err

    import yaml  # installed: dmt-writer writes the project with it

    model_file = ws / "model" / "models" / "factpull.yml"
    assert model_file.is_file(), "no " + str(model_file)
    with open(model_file, "r", encoding="utf-8") as f:
        doc = yaml.safe_load(f)

    entities = doc["entities"]
    assert isinstance(entities, list)
    by_name = {}
    for entity in entities:
        by_name[_field(entity, "name")] = entity
    assert "customers" in by_name, "entities: " + repr(list(by_name))
    assert "orders" in by_name, "entities: " + repr(list(by_name))

    orders = by_name["orders"]
    fks = orders.get("foreign_keys")
    assert isinstance(fks, list), "orders has no foreign_keys: " + repr(orders)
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
        encoding="utf-8",
        errors="replace",
        timeout=600,
    )
    combined = result.stdout + "\n" + result.stderr
    assert result.returncode == 0, (
        "dmt test exited " + repr(result.returncode) + "\nstdout:\n" + result.stdout + "\nstderr:\n" + result.stderr
    )
    assert "0 failed, 0 errored" in combined, "dmt test output:\n" + combined