# hotdocs-criterion: sha256:71f02c2e656f2917dabf74d896674d5148ae946e3098a839a50a3f8aed1cd88e
import os
import subprocess
import sys

import yaml

import build_task


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _real_dmt():
    path = os.path.join(os.path.dirname(sys.executable), "dmt")
    assert os.path.isfile(path), "real dmt command not found at " + repr(path)
    assert os.access(path, os.X_OK), "real dmt command is not executable: " + repr(path)
    return path


def test_cs_model_001_build_with_real_dmt(tmp_path, monkeypatch, capsys):
    dmt = _real_dmt()

    ws = tmp_path / "ws"
    ws.mkdir()
    (ws / "sources").mkdir()
    (ws / "factpull.toml").write_text(
        "[model]\n"
        "provider = \"none\"\n"
        "\n"
        "[output]\n"
        "target = \"duckdb\"\n"
        "duckdb_path = \"factpull.duckdb\"\n",
        encoding="utf-8",
    )
    (ws / "sources" / "customers.csv").write_text(
        "customer_id,name,email\n"
        "1,Alice Anders,alice@example.com\n"
        "2,Bob Brown,bob@example.com\n"
        "3,Carol Clark,carol@example.com\n",
        encoding="utf-8",
    )
    (ws / "sources" / "orders.csv").write_text(
        "order_id,customer_id,total\n"
        "10,1,19.99\n"
        "11,2,5.50\n"
        "12,1,7.25\n"
        "13,3,100.00\n",
        encoding="utf-8",
    )

    repo_root = tmp_path / "repo"
    repo_root.mkdir()

    monkeypatch.setenv("FACTPULL_DMT", dmt)
    monkeypatch.chdir(ws)

    code = build_task.main(["build", "--workspace", str(ws)], repo_root=str(repo_root))
    captured = capsys.readouterr()
    assert code == 0, "build failed:\nSTDOUT:\n" + captured.out + "\nSTDERR:\n" + captured.err

    model_file = ws / "model" / "models" / "factpull.yml"
    assert model_file.is_file()
    with open(model_file, encoding="utf-8") as fh:
        doc = yaml.safe_load(fh)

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

    result = subprocess.run(
        [dmt, "test"],
        cwd=str(ws / "model"),
        capture_output=True,
        text=True,
        timeout=600,
    )
    assert result.returncode == 0, (
        "dmt test failed:\nSTDOUT:\n" + result.stdout + "\nSTDERR:\n" + result.stderr
    )
    assert "0 failed, 0 errored" in result.stdout, result.stdout