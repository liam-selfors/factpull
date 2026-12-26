# hotdocs-criterion: sha256:7b9b95eccb4a15f0cdb500c5677bbbd70c17c78cf2b2406ee1430521a82bab33
import os
import subprocess
import sys

import yaml

import build_task


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def real_dmt():
    path = os.path.join(os.path.dirname(sys.executable), "dmt")
    assert os.path.isfile(path), "real dmt not found at " + repr(path)
    assert os.access(path, os.X_OK), "real dmt is not executable: " + repr(path)
    return path


def make_workspace(tmp_path):
    ws = tmp_path / "ws"
    sources = ws / "sources"
    sources.mkdir(parents=True)
    toml = (
        "[sources]\n"
        + "paths = [" + '"sources"' + "]\n"
        + "\n"
        + "[model]\n"
        + "provider = " + '"none"' + "\n"
        + "\n"
        + "[output]\n"
        + "target = " + '"duckdb"' + "\n"
        + "duckdb_path = " + '"factpull.duckdb"' + "\n"
    )
    (ws / "factpull.toml").write_text(toml, encoding="utf-8")
    (sources / "customers.csv").write_text(
        "customer_id,name,email\n"
        + "1,Alice Anders,alice@example.com\n"
        + "2,Bob Brown,bob@example.com\n"
        + "3,Carol Cruz,carol@example.com\n",
        encoding="utf-8",
    )
    (sources / "orders.csv").write_text(
        "order_id,customer_id,total\n"
        + "101,1,10.50\n"
        + "102,2,20.25\n"
        + "103,1,7.75\n"
        + "104,3,99.99\n",
        encoding="utf-8",
    )
    return ws


def test_cs_model_001_build_writes_fk_and_dmt_tests_pass(tmp_path, monkeypatch, capsys):
    dmt = real_dmt()
    monkeypatch.setenv("FACTPULL_DMT", dmt)
    ws = make_workspace(tmp_path)
    repo_root = tmp_path / "repo"
    repo_root.mkdir()
    monkeypatch.chdir(ws)

    code = build_task.main(["build", "--workspace", str(ws)], repo_root=str(repo_root))
    out = capsys.readouterr()
    assert code == 0, "build failed: stdout=" + repr(out.out) + " stderr=" + repr(out.err)

    model_file = ws / "model" / "models" / "factpull.yml"
    assert model_file.is_file(), "missing " + repr(str(model_file))
    with open(model_file, encoding="utf-8") as fh:
        doc = yaml.safe_load(fh)
    assert isinstance(doc, dict)
    entities = doc["entities"]
    assert isinstance(entities, list)
    by_name = {e["name"]: e for e in entities}
    assert "customers" in by_name, "entities: " + repr(list(by_name))
    assert "orders" in by_name, "entities: " + repr(list(by_name))

    fks = by_name["orders"].get("foreign_keys")
    assert isinstance(fks, list) and len(fks) == 1, "orders foreign_keys: " + repr(fks)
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
    assert proc.returncode == 0, (
        "dmt test exit " + repr(proc.returncode)
        + " stdout=" + repr(proc.stdout) + " stderr=" + repr(proc.stderr)
    )
    assert "0 failed, 0 errored" in proc.stdout, "dmt test stdout: " + repr(proc.stdout)