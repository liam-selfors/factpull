# hotdocs-criterion: sha256:c7caab43784bede6841920913cdbf21529802183de40a873751232b0cafe8413
"""CS-MODEL-001: factpull build infers a model with a foreign key, and the
real dmt's tests pass on the built project."""

import os
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

import build_task


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def real_dmt():
    path = os.path.join(os.path.dirname(sys.executable), "dmt")
    if not os.path.isfile(path):
        pytest.fail("the real dmt command is missing: " + path)
    return path


def tool_root():
    gen = next(p for p in Path(build_task.__file__).resolve().parents if p.name == "gen")
    return str(gen.parent)


def write_workspace(ws):
    (ws / "sources").mkdir(parents=True)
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
    (ws / "sources" / "customers.csv").write_text(
        "customer_id,name,email\n"
        "1,Ann Lee,ann@example.com\n"
        "2,Bob Ray,bob@example.com\n"
        "3,Cy Moe,cy@example.com\n",
        encoding="utf-8",
    )
    (ws / "sources" / "orders.csv").write_text(
        "order_id,customer_id,total\n"
        "10,1,9.50\n"
        "11,2,20.00\n"
        "12,1,5.25\n"
        "13,3,7.00\n",
        encoding="utf-8",
    )


def test_cs_model_001_build_with_real_dmt(tmp_path, monkeypatch, capsys):
    dmt = real_dmt()
    monkeypatch.setenv("FACTPULL_DMT", dmt)

    ws = tmp_path / "ws"
    write_workspace(ws)
    monkeypatch.chdir(ws)

    code = build_task.main(["build", "--workspace", str(ws)], repo_root=tool_root())
    out = capsys.readouterr()
    assert code == 0, "build exited " + repr(code) + "\nstdout:\n" + out.out + "\nstderr:\n" + out.err

    model_file = ws / "model" / "models" / "factpull.yml"
    assert model_file.is_file()
    with open(model_file, encoding="utf-8") as fh:
        doc = yaml.safe_load(fh)
    assert isinstance(doc, dict)
    entities = doc["entities"]
    assert isinstance(entities, list)
    by_name = {e["name"]: e for e in entities}
    assert "customers" in by_name, list(by_name)
    assert "orders" in by_name, list(by_name)

    fks = by_name["orders"].get("foreign_keys")
    assert isinstance(fks, list)
    assert len(fks) == 1, fks
    fk = fks[0]
    assert fk["columns"] == ["customer_id"]
    assert fk["references"] == "ref('customers')"
    assert fk["referenced_columns"] == ["customer_id"]

    result = subprocess.run(
        [dmt, "test"],
        cwd=str(ws / "model"),
        capture_output=True,
        text=True,
        env=dict(os.environ),
        timeout=600,
    )
    assert result.returncode == 0, (
        "dmt test exited " + repr(result.returncode)
        + "\nstdout:\n" + result.stdout + "\nstderr:\n" + result.stderr
    )
    assert "0 failed, 0 errored" in result.stdout + result.stderr, result.stdout + result.stderr