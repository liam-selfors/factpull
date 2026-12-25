# hotdocs-criterion: sha256:1f74646701a7211b7e77d879d00410de88ee9a0445124c426ce2bd252e50b421
import os
import subprocess
import sys
from pathlib import Path

import yaml

import build_task


def _tool_root():
    gen = next(p for p in Path(build_task.__file__).resolve().parents if p.name == "gen")
    return str(gen.parent)


def _real_dmt():
    path = os.path.join(os.path.dirname(sys.executable), "dmt")
    assert os.path.isfile(path), "real dmt not found at " + path
    assert os.access(path, os.X_OK), "real dmt at " + path + " is not executable"
    return path


def _make_workspace(ws):
    ws.mkdir(parents=True, exist_ok=True)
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
    src = ws / "sources"
    src.mkdir()
    (src / "customers.csv").write_text(
        "customer_id,name,email\n"
        "1,Ada Lovelace,ada@example.com\n"
        "2,Grace Hopper,grace@example.com\n"
        "3,Alan Turing,alan@example.com\n",
        encoding="utf-8",
    )
    (src / "orders.csv").write_text(
        "order_id,customer_id,total\n"
        "10,1,9.50\n"
        "11,1,20.25\n"
        "12,2,7.75\n",
        encoding="utf-8",
    )


def _field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def test_cs_model_001_build_with_real_dmt(tmp_path, monkeypatch, capsys):
    dmt = _real_dmt()
    monkeypatch.setenv("FACTPULL_DMT", dmt)

    ws = tmp_path / "ws"
    _make_workspace(ws)
    monkeypatch.chdir(ws)

    code = build_task.main(["build", "--workspace", str(ws)], repo_root=_tool_root())
    out = capsys.readouterr()
    assert code == 0, "build failed: stdout=" + out.out + " stderr=" + out.err

    model_file = ws / "model" / "models" / "factpull.yml"
    assert model_file.is_file()
    with open(model_file, encoding="utf-8") as f:
        doc = yaml.safe_load(f)

    entities = doc["entities"]
    assert isinstance(entities, list)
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

    proc = subprocess.run(
        [dmt, "test"],
        cwd=str(ws / "model"),
        capture_output=True,
        text=True,
        env=dict(os.environ),
        timeout=600,
    )
    assert proc.returncode == 0, "dmt test failed: stdout=" + proc.stdout + " stderr=" + proc.stderr
    assert "0 failed, 0 errored" in proc.stdout