# hotdocs-criterion: sha256:1cdcb8a60683bf086c13d2ea21dc7c6030ecb7fee5b63b858c5ad616ce5c8790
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
    assert os.path.isfile(path), "the real dmt command is missing at " + repr(path)
    assert os.access(path, os.X_OK), "the real dmt command is not executable at " + repr(path)
    return path


def _write_workspace(ws):
    ws.mkdir(parents=True, exist_ok=True)
    toml = (
        "[sources]\n"
        "paths = [" + repr("sources").replace("'", '"') + "]\n"
        "\n"
        "[model]\n"
        "provider = \"none\"\n"
        "\n"
        "[output]\n"
        "target = \"duckdb\"\n"
        "duckdb_path = \"factpull.duckdb\"\n"
    )
    (ws / "factpull.toml").write_text(toml, encoding="utf-8")
    src = ws / "sources"
    src.mkdir()
    (src / "customers.csv").write_text(
        "customer_id,name,email\n"
        "1,Alice Smith,alice@example.com\n"
        "2,Bob Jones,bob@example.com\n"
        "3,Carol White,carol@example.com\n"
        "4,Dan Brown,dan@example.com\n",
        encoding="utf-8",
    )
    (src / "orders.csv").write_text(
        "order_id,customer_id,total\n"
        "101,1,19.99\n"
        "102,2,5.50\n"
        "103,3,120.00\n"
        "104,1,7.25\n"
        "105,2,42.10\n"
        "106,4,3.75\n",
        encoding="utf-8",
    )


def test_cs_model_001_build_with_real_dmt(tmp_path, monkeypatch, capsys):
    dmt = _real_dmt()
    monkeypatch.setenv("FACTPULL_DMT", dmt)

    ws = tmp_path / "ws"
    _write_workspace(ws)
    monkeypatch.chdir(ws)

    code = build_task.main(["build", "--workspace", str(ws)], repo_root=_tool_root())
    out = capsys.readouterr()
    assert code == 0, "build failed:\nstdout:\n" + out.out + "\nstderr:\n" + out.err

    model_file = ws / "model" / "models" / "factpull.yml"
    assert model_file.is_file(), "missing " + str(model_file)
    doc = yaml.safe_load(model_file.read_text(encoding="utf-8"))
    assert isinstance(doc, dict)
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
        env=dict(os.environ),
        timeout=600,
    )
    combined = proc.stdout + "\n" + proc.stderr
    assert proc.returncode == 0, "dmt test failed:\n" + combined
    assert "0 failed, 0 errored" in combined, combined