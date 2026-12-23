# hotdocs-criterion: sha256:5aaa051fe5acf74ef24d7d4ebb69ecaa4565f5b9027275650e883ebfaee66bb8
import os
import subprocess
import sys
from pathlib import Path

import build_task


def _tool_root():
    gen = next(p for p in Path(build_task.__file__).resolve().parents if p.name == "gen")
    return str(gen.parent)


def _real_dmt():
    path = os.path.join(os.path.dirname(sys.executable), "dmt")
    assert os.path.isfile(path), "real dmt not found at " + repr(path)
    assert os.access(path, os.X_OK), "real dmt at " + repr(path) + " is not executable"
    return path


def _field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def test_cs_model_001_build_with_real_dmt_writes_fk_and_tests_pass(tmp_path, monkeypatch, capsys):
    dmt = _real_dmt()
    monkeypatch.setenv("FACTPULL_DMT", dmt)

    ws = tmp_path / "ws"
    sources = ws / "sources"
    sources.mkdir(parents=True)
    (ws / "factpull.toml").write_text(
        "[model]\n"
        "provider = " + '"none"' + "\n"
        "\n"
        "[output]\n"
        "target = " + '"duckdb"' + "\n"
        "duckdb_path = " + '"factpull.duckdb"' + "\n",
        encoding="utf-8",
    )
    (sources / "customers.csv").write_text(
        "customer_id,name,email\n"
        "1,Alice Anders,alice@example.com\n"
        "2,Bob Brown,bob@example.com\n"
        "3,Carol Clark,carol@example.com\n"
        "4,Dan Dorsey,dan@example.com\n",
        encoding="utf-8",
    )
    (sources / "orders.csv").write_text(
        "order_id,customer_id,total\n"
        "101,1,10.50\n"
        "102,2,20.00\n"
        "103,1,7.25\n"
        "104,3,99.99\n"
        "105,4,5.00\n"
        "106,2,12.40\n",
        encoding="utf-8",
    )

    monkeypatch.chdir(ws)
    code = build_task.main(["build", "--workspace", str(ws)], repo_root=_tool_root())
    out = capsys.readouterr()
    assert code == 0, "build exited " + repr(code) + "\nstdout:\n" + out.out + "\nstderr:\n" + out.err

    import yaml

    model_file = ws / "model" / "models" / "factpull.yml"
    assert model_file.is_file()
    doc = yaml.safe_load(model_file.read_text(encoding="utf-8"))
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
        timeout=600,
    )
    assert proc.returncode == 0, "dmt test exited " + repr(proc.returncode) + "\n" + proc.stdout + "\n" + proc.stderr
    assert "0 failed, 0 errored" in proc.stdout