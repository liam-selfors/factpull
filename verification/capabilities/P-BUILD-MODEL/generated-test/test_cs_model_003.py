# hotdocs-criterion: sha256:12044aa74f3f0781b760b4d2608f4b2b1d295b3f8717c76cb3e1437f21421a59
import hashlib
import json
import os
import socket
import subprocess
import sys
import urllib.parse
from pathlib import Path

import build_task
import dmt_writer
import fp_records
import table_ingest
import table_modeler


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def tool_root():
    gen = next(p for p in Path(build_task.__file__).resolve().parents if p.name == "gen")
    return str(gen.parent)


def real_dmt():
    path = os.path.join(os.path.dirname(sys.executable), "dmt")
    if not (os.path.isfile(path) and os.access(path, os.X_OK)):
        raise AssertionError("the real dmt command is missing at " + path)
    return path


def free_closed_port():
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    return port


def test_cs_model_003_postgres_password_survives_and_plan_fails_at_connection(tmp_path, monkeypatch, capsys):
    dmt = real_dmt()
    monkeypatch.setenv("FACTPULL_DMT", dmt)
    monkeypatch.delenv("FACTPULL_PG_PASSWORD", raising=False)
    root = tool_root()

    port = free_closed_port()
    password = "p'a\"b\\c#d:e{{ x }}f"
    encoded = urllib.parse.quote(password, safe="")
    url = "postgresql://factpull:" + encoded + "@127.0.0.1:" + str(port) + "/postgres"

    ws = tmp_path / "ws"
    sources = ws / "sources"
    sources.mkdir(parents=True)
    csv_path = sources / "customers.csv"
    csv_bytes = b"customer_id,name\n1,Ann\n2,Bob\n"
    csv_path.write_bytes(csv_bytes)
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

    code = build_task.main(["build", "--workspace", str(ws)], repo_root=root)
    captured = capsys.readouterr()
    assert code == 1, "stdout:\n" + captured.out + "\nstderr:\n" + captured.err
    assert "factpull: dmt plan failed" in captured.err, captured.err
    assert "dmt compile failed" not in captured.err, captured.err

    model_dir = ws / "model"
    assert not model_dir.exists(), "a failed first build must leave no model/"

    source = fp_records.Source(
        source_id="sources/customers.csv",
        kind="table",
        path=str(csv_path),
        content_hash=hashlib.sha256(csv_bytes).hexdigest(),
        media_type="text/csv",
        meta={},
    )
    table_set = table_ingest.read_tables([source], repo_root=root)
    model = table_modeler.build_model(
        field(table_set, "profiles"), field(table_set, "inclusions"), repo_root=root
    )
    dmt_writer.write_project(model, str(model_dir), "postgres", duckdb_path, url, repo_root=root)
    assert (model_dir / "dmt_project.yml").is_file()

    env_with = os.environ.copy()
    env_with["FACTPULL_PG_PASSWORD"] = password
    res = subprocess.run([dmt, "compile"], cwd=str(model_dir), env=env_with,
                         capture_output=True, text=True)
    assert res.returncode == 0, "with password:\n" + res.stdout + "\n" + res.stderr

    env_without = os.environ.copy()
    env_without.pop("FACTPULL_PG_PASSWORD", None)
    res = subprocess.run([dmt, "compile"], cwd=str(model_dir), env=env_without,
                         capture_output=True, text=True)
    assert res.returncode == 0, "without password:\n" + res.stdout + "\n" + res.stderr