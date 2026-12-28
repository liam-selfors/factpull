# hotdocs-criterion: sha256:a80c12f8b824cabc3b9fbf54d9e50e2eba5d49899928e4862a6ffd37f18e3226
import json
import os
import socket
import subprocess
import sys
import urllib.parse
from pathlib import Path

import pytest

import build_task
import dmt_writer
import fp_records


PASSWORD = "p'q\"r\\s#t:u{{ x }}v"


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _tool_root():
    for p in Path(build_task.__file__).resolve().parents:
        if p.name == "gen":
            return str(p.parent)
    return "."


def _real_dmt():
    path = os.path.join(os.path.dirname(sys.executable), "dmt")
    if not os.path.isfile(path):
        pytest.fail("the real dmt command is missing: " + path)
    return path


def _closed_port():
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    return port


def _customers_model():
    return fp_records.model_from_dict({
        "entity_types": [
            {
                "name": "customers",
                "description": "Rows of customers.csv.",
                "primary_key": ["customer_id"],
                "fields": [
                    {"name": "customer_id", "type": "bigint", "nullable": False,
                     "description": "From column \"customer_id\".", "accepted_values": None},
                    {"name": "name", "type": "string", "nullable": True,
                     "description": "From column \"name\".", "accepted_values": None},
                ],
                "source_ids": ["sources/customers.csv"],
            }
        ],
        "relationships": [],
    })


def test_cs_model_003_postgres_password_compiles_and_plan_fails_at_connection(tmp_path, monkeypatch, capsys):
    dmt = _real_dmt()
    monkeypatch.setenv("FACTPULL_DMT", dmt)
    monkeypatch.delenv("FACTPULL_PG_PASSWORD", raising=False)

    port = _closed_port()
    url = ("postgresql://factpull:" + urllib.parse.quote(PASSWORD, safe="")
           + "@127.0.0.1:" + str(port) + "/factpull")

    ws = tmp_path / "ws"
    (ws / "sources").mkdir(parents=True)
    (ws / "sources" / "customers.csv").write_text(
        "customer_id,name\n1,Ann\n2,Bob\n", encoding="utf-8")
    duckdb_path = str(tmp_path / "factpull.duckdb")
    toml = (
        "[sources]\n"
        "paths = [\"sources\"]\n"
        "\n"
        "[model]\n"
        "provider = \"none\"\n"
        "\n"
        "[output]\n"
        "target = \"postgres\"\n"
        "duckdb_path = " + json.dumps(duckdb_path) + "\n"
        "postgres_url = " + json.dumps(url) + "\n"
    )
    (ws / "factpull.toml").write_text(toml, encoding="utf-8")

    root = _tool_root()
    rc = build_task.main(["build", "--workspace", str(ws)], repo_root=root)
    out, err = capsys.readouterr()

    assert rc == 1, "stdout:\n" + out + "\nstderr:\n" + err
    assert "factpull: dmt plan failed" in err, err
    assert "dmt compile failed" not in err, err

    model_dir = ws / "model"
    assert not model_dir.exists(), "a failed first build left model/ behind"

    dmt_writer.write_project(_customers_model(), str(model_dir), "postgres",
                             duckdb_path, url, repo_root=root)
    assert (model_dir / "profiles.yml").is_file()

    env_with = dict(os.environ)
    env_with["FACTPULL_PG_PASSWORD"] = PASSWORD
    r1 = subprocess.run([dmt, "compile"], cwd=str(model_dir), env=env_with,
                        capture_output=True, text=True, timeout=300)
    assert r1.returncode == 0, "with password:\n" + r1.stdout + "\n" + r1.stderr

    env_without = dict(os.environ)
    env_without.pop("FACTPULL_PG_PASSWORD", None)
    r2 = subprocess.run([dmt, "compile"], cwd=str(model_dir), env=env_without,
                        capture_output=True, text=True, timeout=300)
    assert r2.returncode == 0, "without password:\n" + r2.stdout + "\n" + r2.stderr