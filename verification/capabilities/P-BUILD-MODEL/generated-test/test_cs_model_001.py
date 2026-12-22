# hotdocs-criterion: sha256:5953372ca348410a1e8197605e78804174a2757fa5699808434f423d165c2bb8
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
    assert os.path.isfile(path), "real dmt command missing at " + path
    assert os.access(path, os.X_OK), "real dmt command not executable at " + path
    return path


def _field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _write_workspace(ws):
    (ws / "sources").mkdir(parents=True)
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

    customers = ["customer_id,name,email"]
    names = ["Alice Adams", "Bob Brown", "Carol Clark", "Dan Davis", "Eve Evans", "Frank Fox"]
    for i, name in enumerate(names, start=1):
        email = name.split()[0].lower() + "@example.com"
        customers.append(str(i) + "," + name + "," + email)
    (ws / "sources" / "customers.csv").write_text("\n".join(customers) + "\n", encoding="utf-8")

    orders = ["order_id,customer_id,total"]
    order_customers = [1, 2, 2, 3, 1, 4, 5, 3, 6, 2]
    totals = ["10.50", "20.00", "7.25", "99.99", "15.00", "42.10", "3.50", "60.00", "12.75", "8.40"]
    for i, (cid, total) in enumerate(zip(order_customers, totals), start=101):
        orders.append(str(i) + "," + str(cid) + "," + total)
    (ws / "sources" / "orders.csv").write_text("\n".join(orders) + "\n", encoding="utf-8")


def test_cs_model_001_build_writes_foreign_key_and_dmt_tests_pass(tmp_path, monkeypatch, capsys):
    import yaml

    dmt = _real_dmt()
    monkeypatch.setenv("FACTPULL_DMT", dmt)

    ws = tmp_path / "ws"
    ws.mkdir()
    _write_workspace(ws)
    monkeypatch.chdir(ws)

    code = build_task.main(["build", "--workspace", str(ws)], repo_root=_tool_root())
    captured = capsys.readouterr()
    assert code == 0, "build failed:\nstdout:\n" + captured.out + "\nstderr:\n" + captured.err

    model_file = ws / "model" / "models" / "factpull.yml"
    assert model_file.is_file()
    doc = yaml.safe_load(model_file.read_text(encoding="utf-8"))
    entities = doc["entities"]
    by_name = {e["name"]: e for e in entities}
    assert "customers" in by_name, list(by_name)
    assert "orders" in by_name, list(by_name)

    fks = by_name["orders"].get("foreign_keys")
    assert isinstance(fks, list)
    assert len(fks) == 1, fks
    fk = fks[0]
    assert fk["columns"] == ["customer_id"]
    assert fk["references"] == "ref('customers')"
    assert fk["referenced_columns"] == ["customer_id"]

    result = subprocess.run(
        [dmt, "test"],
        cwd=str(ws / "model"),
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=600,
    )
    assert result.returncode == 0, "dmt test failed:\n" + result.stdout + "\n" + result.stderr
    assert "0 failed, 0 errored" in result.stdout, result.stdout + "\n" + result.stderr