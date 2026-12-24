# hotdocs-criterion: sha256:7a8f4d609eca56c98ba7aa14a75f40986aed3ef8370e245c0ac3c203e9e08dc2
import os
import subprocess
import sys
from pathlib import Path

import build_task


def _real_dmt():
    return os.path.join(os.path.dirname(sys.executable), "dmt")


def _tool_root():
    gen = next(p for p in Path(build_task.__file__).resolve().parents if p.name == "gen")
    return str(gen.parent)


def _write_workspace(ws):
    ws.mkdir(parents=True, exist_ok=True)
    (ws / "factpull.toml").write_text(
        "[sources]\n"
        "paths = [\"sources\"]\n"
        "\n"
        "[model]\n"
        "provider = \"none\"\n"
        "\n"
        "[output]\n"
        "target = \"duckdb\"\n"
        "duckdb_path = \"factpull.duckdb\"\n",
        encoding="utf-8",
    )
    sources = ws / "sources"
    sources.mkdir()
    (sources / "customers.csv").write_text(
        "customer_id,name,email\n"
        "1,Ada Lovelace,ada@example.com\n"
        "2,Alan Turing,alan@example.com\n"
        "3,Grace Hopper,grace@example.com\n",
        encoding="utf-8",
    )
    (sources / "orders.csv").write_text(
        "order_id,customer_id,total\n"
        "101,1,10.50\n"
        "102,2,20.00\n"
        "103,1,5.25\n"
        "104,3,99.99\n",
        encoding="utf-8",
    )


def test_cs_model_001_build_with_real_dmt(tmp_path, monkeypatch, capsys):
    import yaml

    dmt = _real_dmt()
    assert os.path.isfile(dmt), "real dmt not found at " + dmt
    monkeypatch.setenv("FACTPULL_DMT", dmt)

    ws = tmp_path / "ws"
    _write_workspace(ws)
    monkeypatch.chdir(ws)

    code = build_task.main(["build", "--workspace", str(ws)], repo_root=_tool_root())
    out = capsys.readouterr()
    assert code == 0, "build failed: stdout=" + out.out + " stderr=" + out.err

    model_file = ws / "model" / "models" / "factpull.yml"
    assert model_file.is_file()
    with open(model_file, encoding="utf-8") as f:
        doc = yaml.safe_load(f)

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

    proc = subprocess.run(
        [dmt, "test"],
        cwd=str(ws / "model"),
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=600,
    )
    assert proc.returncode == 0, "dmt test failed: stdout=" + proc.stdout + " stderr=" + proc.stderr
    assert "0 failed, 0 errored" in proc.stdout