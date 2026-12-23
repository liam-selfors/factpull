# hotdocs-criterion: sha256:e79dab9fdfe46519426e842be5906434d89a8d04e035ffe7f47b2852cef4f965
import json
import os
import socket
import subprocess
import sys
import urllib.parse

import build_task
import dmt_writer
import fp_records


PASSWORD = "p'w\"q\\r#s:t{{ x }}u"


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def real_dmt():
    path = os.path.join(os.path.dirname(sys.executable), "dmt")
    assert os.path.isfile(path), "the real dmt command is missing: " + path
    assert os.access(path, os.X_OK), "the real dmt command is not executable: " + path
    return path


def closed_port():
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    finally:
        sock.close()
    return port


def customers_model():
    return fp_records.model_from_dict({
        "entity_types": [{
            "name": "customers",
            "description": "Rows of customers.csv.",
            "primary_key": ["customer_id"],
            "fields": [
                {"name": "customer_id", "type": "bigint", "nullable": False,
                 "description": 'From column "customer_id".', "accepted_values": None},
                {"name": "name", "type": "string", "nullable": False,
                 "description": 'From column "name".', "accepted_values": None},
            ],
            "source_ids": ["sources/customers.csv"],
        }],
        "relationships": [],
    })


def test_cs_model_003_postgres_password_reaches_plan(tmp_path, monkeypatch, capsys):
    dmt = real_dmt()
    monkeypatch.setenv("FACTPULL_DMT", dmt)
    monkeypatch.delenv("FACTPULL_PG_PASSWORD", raising=False)

    port = closed_port()
    encoded = urllib.parse.quote(PASSWORD, safe="")
    url = "postgresql://factpull:" + encoded + "@127.0.0.1:" + str(port) + "/postgres"

    ws = tmp_path / "ws"
    (ws / "sources").mkdir(parents=True)
    (ws / "sources" / "customers.csv").write_text(
        "customer_id,name\n1,Alice\n2,Bob\n3,Carol\n", encoding="utf-8")
    duckdb_path = str(tmp_path / "unused.duckdb")
    toml = (
        "[model]\n"
        "provider = \"none\"\n"
        "\n"
        "[output]\n"
        "target = \"postgres\"\n"
        "duckdb_path = " + json.dumps(duckdb_path) + "\n"
        "postgres_url = " + json.dumps(url) + "\n"
    )
    (ws / "factpull.toml").write_text(toml, encoding="utf-8")

    repo_root = tmp_path / "repo"
    repo_root.mkdir()

    rc = build_task.main(["build", "--workspace", str(ws)], repo_root=str(repo_root))
    captured = capsys.readouterr()
    assert rc == 1, "stdout:\n" + captured.out + "\nstderr:\n" + captured.err
    assert "factpull: dmt plan failed" in captured.err, captured.err
    assert "dmt compile failed" not in captured.err, captured.err

    project_dir = ws / "model"
    assert not project_dir.exists(), "a failed first build left a model/ folder"

    dmt_writer.write_project(customers_model(), str(project_dir), "postgres",
                             duckdb_path, url, repo_root=str(repo_root))

    env_with = dict(os.environ)
    env_with["FACTPULL_PG_PASSWORD"] = PASSWORD
    result = subprocess.run([dmt, "compile"], cwd=str(project_dir), env=env_with,
                            capture_output=True, text=True, errors="replace")
    assert result.returncode == 0, (
        "with password: stdout:\n" + result.stdout + "\nstderr:\n" + result.stderr)

    env_without = dict(os.environ)
    env_without.pop("FACTPULL_PG_PASSWORD", None)
    result = subprocess.run([dmt, "compile"], cwd=str(project_dir), env=env_without,
                            capture_output=True, text=True, errors="replace")
    assert result.returncode == 0, (
        "without password: stdout:\n" + result.stdout + "\nstderr:\n" + result.stderr)