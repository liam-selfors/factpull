# hotdocs-criterion: sha256:8e1d66e9fdf29253fc330397d1b8f34a00cd9a37a1c0a922ab559a01d6cb19ce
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
    assert os.path.isfile(path), "the real dmt command is missing at " + repr(path)
    assert os.access(path, os.X_OK), "the real dmt command is not executable at " + repr(path)
    return path


def _make_workspace(tmp_path):
    ws = tmp_path / "ws"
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
        "1,Alice Andersen,alice@example.com\n"
        "2,Bob Brown,bob@example.com\n"
        "3,Carol Clark,carol@example.com\n",
        encoding="utf-8",
    )
    (sources / "orders.csv").write_text(
        "order_id,customer_id,total\n"
        "10,1,9.50\n"
        "11,1,20.00\n"
        "12,2,15.25\n",
        encoding="utf-8",
    )
    return ws


def test_cs_model_001_build_with_real_dmt(tmp_path, monkeypatch, capsys):
    import yaml

    dmt = _real_dmt()
    monkeypatch.setenv("FACTPULL_DMT", dmt)
    ws = _make_workspace(tmp_path)
    monkeypatch.chdir(ws)

    code = build_task.main(["build", "--workspace", str(ws)], repo_root=_tool_root())
    out = capsys.readouterr()
    assert code == 0, "build exited " + repr(code) + "\nstdout:\n" + out.out + "\nstderr:\n" + out.err

    model_file = ws / "model" / "models" / "factpull.yml"
    assert model_file.is_file(), "no " + str(model_file)
    doc = yaml.safe_load(model_file.read_text(encoding="utf-8"))
    assert isinstance(doc, dict)
    entities = doc.get("entities")
    assert isinstance(entities, list)
    by_name = {e.get("name"): e for e in entities if isinstance(e, dict)}
    assert "customers" in by_name, "entities: " + repr(list(by_name))
    assert "orders" in by_name, "entities: " + repr(list(by_name))

    fks = by_name["orders"].get("foreign_keys")
    assert isinstance(fks, list) and len(fks) == 1, "orders foreign_keys: " + repr(fks)
    fk = fks[0]
    assert fk.get("columns") == ["customer_id"]
    assert fk.get("references") == "ref('customers')"
    assert fk.get("referenced_columns") == ["customer_id"]

    proc = subprocess.run(
        [dmt, "test"],
        cwd=str(ws / "model"),
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=600,
    )
    assert proc.returncode == 0, (
        "dmt test exited " + repr(proc.returncode) + "\nstdout:\n" + proc.stdout + "\nstderr:\n" + proc.stderr
    )
    assert "0 failed, 0 errored" in proc.stdout, "stdout:\n" + proc.stdout + "\nstderr:\n" + proc.stderr