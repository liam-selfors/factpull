# hotdocs-criterion: sha256:1fbcdfe329936e931cdd47dca54536c05315b58bd7cc5473c320c21e70c73c04
import os
import subprocess
import sys

import build_task


def _real_dmt():
    path = os.path.join(os.path.dirname(sys.executable), "dmt")
    assert os.path.isfile(path), "real dmt command not found at " + repr(path)
    assert os.access(path, os.X_OK), "real dmt command is not executable: " + repr(path)
    return path


def _write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="") as f:
        f.write(text)


def test_cs_model_001_build_with_real_dmt_infers_foreign_key(tmp_path, monkeypatch):
    dmt = _real_dmt()
    monkeypatch.setenv("FACTPULL_DMT", dmt)
    monkeypatch.delenv("FACTPULL_PG_PASSWORD", raising=False)

    workspace = tmp_path / "ws"
    workspace.mkdir()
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
    _write(str(workspace / "factpull.toml"), toml)
    _write(
        str(workspace / "sources" / "customers.csv"),
        "customer_id,name,email\n"
        "1,Alice Adams,alice@example.com\n"
        "2,Bob Brown,bob@example.com\n"
        "3,Carol Clark,carol@example.com\n"
        "4,Dan Davis,dan@example.com\n",
    )
    _write(
        str(workspace / "sources" / "orders.csv"),
        "order_id,customer_id,total\n"
        "100,1,10.50\n"
        "101,2,20.00\n"
        "102,1,5.25\n"
        "103,3,7.75\n"
        "104,2,12.00\n",
    )

    repo_root = tmp_path / "repo"
    repo_root.mkdir()
    monkeypatch.chdir(workspace)

    code = build_task.main(["build", "--workspace", str(workspace)], repo_root=str(repo_root))
    assert code == 0

    model_dir = workspace / "model"
    model_file = model_dir / "models" / "factpull.yml"
    assert model_file.is_file()

    import yaml  # installed: the component under test writes its files with it

    with open(str(model_file), encoding="utf-8") as f:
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

    result = subprocess.run(
        [dmt, "test"],
        cwd=str(model_dir),
        capture_output=True,
        text=True,
        timeout=600,
    )
    assert result.returncode == 0, result.stdout + "\n" + result.stderr
    assert "0 failed, 0 errored" in result.stdout, result.stdout + "\n" + result.stderr