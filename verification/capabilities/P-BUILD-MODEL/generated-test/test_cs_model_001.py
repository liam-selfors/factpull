# hotdocs-criterion: sha256:68a0f0aee6b11b7759b35a7ec05f039817a1da090728b520a87137019758eaaf
"""CS-MODEL-001: factpull build with the real dmt writes a model whose
orders entity has a foreign key to customers, and dmt's tests pass."""

import os
import subprocess
import sys

import yaml

import build_task


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _real_dmt():
    path = os.path.join(os.path.dirname(sys.executable), "dmt")
    assert os.path.isfile(path), "real dmt not found at " + path
    return path


def _write(path, text):
    with open(path, "w", encoding="utf-8", newline="") as handle:
        handle.write(text)


def test_cs_model_001_build_with_real_dmt(tmp_path, monkeypatch, capsys):
    dmt = _real_dmt()
    monkeypatch.setenv("FACTPULL_DMT", dmt)

    workspace = tmp_path / "ws"
    sources = workspace / "sources"
    sources.mkdir(parents=True)
    repo_root = tmp_path / "repo"
    repo_root.mkdir()

    toml = (
        "[model]\n"
        "provider = " + '"none"' + "\n"
        "\n"
        "[output]\n"
        "target = " + '"duckdb"' + "\n"
        "duckdb_path = " + '"factpull.duckdb"' + "\n"
    )
    _write(str(workspace / "factpull.toml"), toml)

    _write(
        str(sources / "customers.csv"),
        "customer_id,name,email\n"
        "101,Alice Archer,alice@example.com\n"
        "102,Bob Baker,bob@example.com\n"
        "103,Carol Cooper,carol@example.com\n",
    )
    _write(
        str(sources / "orders.csv"),
        "order_id,customer_id,total\n"
        "5001,101,10.50\n"
        "5002,102,20.00\n"
        "5003,101,7.25\n",
    )

    monkeypatch.chdir(str(workspace))
    code = build_task.main(
        ["build", "--workspace", str(workspace)], repo_root=str(repo_root)
    )
    captured = capsys.readouterr()
    assert code == 0, "build failed:\nstdout:\n" + captured.out + "\nstderr:\n" + captured.err

    model_path = workspace / "model" / "models" / "factpull.yml"
    assert model_path.is_file()
    with open(str(model_path), encoding="utf-8") as handle:
        doc = yaml.safe_load(handle)

    entities = doc["entities"]
    by_name = {field(e, "name"): e for e in entities}
    assert "customers" in by_name
    assert "orders" in by_name

    orders = by_name["orders"]
    fks = orders["foreign_keys"]
    assert isinstance(fks, list)
    assert len(fks) == 1
    fk = fks[0]
    assert fk["columns"] == ["customer_id"]
    assert fk["references"] == "ref('customers')"
    assert fk["referenced_columns"] == ["customer_id"]

    result = subprocess.run(
        [dmt, "test"],
        cwd=str(workspace / "model"),
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=600,
    )
    assert result.returncode == 0, (
        "dmt test failed:\nstdout:\n" + result.stdout + "\nstderr:\n" + result.stderr
    )
    assert "0 failed, 0 errored" in result.stdout, (
        "stdout:\n" + result.stdout + "\nstderr:\n" + result.stderr
    )