# hotdocs-criterion: sha256:10efec83d7af6ede1007698e847d25fe4d45d52300d17148dea785e234972075
import os
import subprocess
import sys
from pathlib import Path

import build_task


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _tool_root():
    gen = next(p for p in Path(build_task.__file__).resolve().parents if p.name == "gen")
    return str(gen.parent)


def _real_dmt():
    path = os.path.join(os.path.dirname(sys.executable), "dmt")
    assert os.path.isfile(path), "the real dmt command is missing at " + path
    assert os.access(path, os.X_OK), "the real dmt command is not executable at " + path
    return path


def _make_workspace(root):
    ws = root / "ws"
    sources = ws / "sources"
    sources.mkdir(parents=True)
    toml = (
        "[sources]\n"
        "paths = [\"sources\"]\n"
        "\n"
        "[model]\n"
        "provider = \"none\"\n"
        "\n"
        "[output]\n"
        "target = \"duckdb\"\n"
        "duckdb_path = \"factpull.duckdb\"\n"
    )
    (ws / "factpull.toml").write_text(toml, encoding="utf-8")
    (sources / "customers.csv").write_text(
        "customer_id,name,email\n"
        "1,Ada Lovelace,ada@example.com\n"
        "2,Grace Hopper,grace@example.com\n"
        "3,Alan Turing,alan@example.com\n",
        encoding="utf-8",
    )
    (sources / "orders.csv").write_text(
        "order_id,customer_id,total\n"
        "100,1,10.50\n"
        "101,2,20.00\n"
        "102,1,5.25\n"
        "103,3,7.75\n"
        "104,2,12.00\n",
        encoding="utf-8",
    )
    return ws


def test_cs_model_001_build_with_real_dmt(tmp_path, monkeypatch, capsys):
    import yaml

    dmt = _real_dmt()
    monkeypatch.setenv("FACTPULL_DMT", dmt)
    ws = _make_workspace(tmp_path)
    monkeypatch.chdir(tmp_path)

    code = build_task.main(["build", "--workspace", str(ws)], repo_root=_tool_root())
    captured = capsys.readouterr()
    assert code == 0, "build failed:\nstdout:\n" + captured.out + "\nstderr:\n" + captured.err

    model_file = ws / "model" / "models" / "factpull.yml"
    assert model_file.is_file()
    doc = yaml.safe_load(model_file.read_text(encoding="utf-8"))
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
        timeout=600,
    )
    assert result.returncode == 0, "dmt test failed:\n" + result.stdout + "\n" + result.stderr
    assert "0 failed, 0 errored" in result.stdout, result.stdout + "\n" + result.stderr