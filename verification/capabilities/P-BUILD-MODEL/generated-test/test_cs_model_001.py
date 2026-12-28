# hotdocs-criterion: sha256:6f524b1594a53ba351fddd1d9b5a3648247cf9e50fbdfa8c8e3c1e0cf40655bd
"""CS-MODEL-001: factpull build with the real dmt infers a model with a
foreign key from orders to customers, and dmt's own tests pass."""

import os
import subprocess
import sys
from pathlib import Path

import build_task


def _tool_root():
    gen = next(p for p in Path(build_task.__file__).resolve().parents if p.name == "gen")
    return str(gen.parent)


def _real_dmt():
    # The file "dmt" in the folder of the running interpreter, links not resolved.
    return os.path.join(os.path.dirname(sys.executable), "dmt")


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
    src = ws / "sources"
    src.mkdir()
    (src / "customers.csv").write_text(
        "customer_id,name,email\n"
        "1,Alice Smith,alice@example.com\n"
        "2,Bob Jones,bob@example.com\n"
        "3,Carol White,carol@example.com\n",
        encoding="utf-8",
    )
    (src / "orders.csv").write_text(
        "order_id,customer_id,total\n"
        "101,1,19.99\n"
        "102,2,5.50\n"
        "103,1,42.00\n"
        "104,3,7.25\n"
        "105,2,13.10\n",
        encoding="utf-8",
    )


def test_cs_model_001_build_with_real_dmt(tmp_path, monkeypatch, capsys):
    dmt = _real_dmt()
    # When the real dmt is missing the test fails; it is not skipped and no fake is written.
    assert os.path.isfile(dmt), "real dmt not found at " + repr(dmt)
    assert os.access(dmt, os.X_OK), "real dmt at " + repr(dmt) + " is not executable"

    ws = tmp_path / "ws"
    _write_workspace(ws)

    monkeypatch.setenv("FACTPULL_DMT", dmt)
    monkeypatch.chdir(ws)

    code = build_task.main(["build", "--workspace", str(ws)], repo_root=_tool_root())
    captured = capsys.readouterr()
    assert code == 0, (
        "factpull build exited " + repr(code)
        + "\nstdout:\n" + captured.out + "\nstderr:\n" + captured.err
    )

    import yaml  # used by the criterion to read the model file

    model_file = ws / "model" / "models" / "factpull.yml"
    assert model_file.is_file(), "missing " + str(model_file)
    doc = yaml.safe_load(model_file.read_text(encoding="utf-8"))
    assert isinstance(doc, dict)
    entities = doc.get("entities")
    assert isinstance(entities, list)

    by_name = {}
    for e in entities:
        assert isinstance(e, dict)
        by_name[e.get("name")] = e
    assert "customers" in by_name, "entities: " + repr(list(by_name))
    assert "orders" in by_name, "entities: " + repr(list(by_name))

    fks = by_name["orders"].get("foreign_keys")
    assert isinstance(fks, list), "orders has no foreign_keys: " + repr(by_name["orders"])
    assert len(fks) == 1, "orders foreign_keys: " + repr(fks)
    fk = fks[0]
    assert fk.get("columns") == ["customer_id"]
    assert fk.get("references") == "ref('customers')"
    assert fk.get("referenced_columns") == ["customer_id"]

    proc = subprocess.run(
        [dmt, "test"],
        cwd=str(ws / "model"),
        capture_output=True,
        text=True,
        timeout=600,
    )
    assert proc.returncode == 0, (
        "dmt test exited " + repr(proc.returncode)
        + "\nstdout:\n" + proc.stdout + "\nstderr:\n" + proc.stderr
    )
    assert "0 failed, 0 errored" in proc.stdout, (
        "stdout:\n" + proc.stdout + "\nstderr:\n" + proc.stderr
    )