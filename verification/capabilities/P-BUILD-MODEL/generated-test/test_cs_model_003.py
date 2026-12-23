# hotdocs-criterion: sha256:4c16dda59b5566c55dd0c96d591ece55079958485e035aaaa179e7e863ca1182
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


def _tool_root():
    gen = next(p for p in Path(build_task.__file__).resolve().parents if p.name == "gen")
    return str(gen.parent)


def _real_dmt():
    dmt = os.path.join(os.path.dirname(sys.executable), "dmt")
    assert os.path.isfile(dmt) and os.access(dmt, os.X_OK), (
        "the real dmt command is missing at " + dmt
    )
    return dmt


def _closed_port():
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    return port


def test_cs_model_003_postgres_password_survives_real_dmt(tmp_path, monkeypatch, capsys):
    dmt = _real_dmt()
    monkeypatch.setenv("FACTPULL_DMT", dmt)
    monkeypatch.delenv("FACTPULL_PG_PASSWORD", raising=False)
    root = _tool_root()

    password = "a'b\"c\\d#e:f{{ x }}g"
    encoded = urllib.parse.quote(password, safe="")
    port = _closed_port()
    postgres_url = "postgresql://factpull:" + encoded + "@127.0.0.1:" + str(port) + "/factpull"

    ws = tmp_path / "ws"
    (ws / "sources").mkdir(parents=True)
    csv_path = ws / "sources" / "customers.csv"
    csv_path.write_text("customer_id,name\n1,Ann\n2,Bob\n", encoding="utf-8")
    toml = (
        "[model]\n"
        + "provider = " + json.dumps("none") + "\n"
        + "\n[output]\n"
        + "target = " + json.dumps("postgres") + "\n"
        + "postgres_url = " + json.dumps(postgres_url) + "\n"
    )
    (ws / "factpull.toml").write_text(toml, encoding="utf-8")

    code = build_task.main(["build", "--workspace", str(ws)], repo_root=root)
    captured = capsys.readouterr()
    assert code == 1, "stdout:\n" + captured.out + "\nstderr:\n" + captured.err
    assert "factpull: dmt plan failed" in captured.err, captured.err
    assert "dmt compile failed" not in captured.err, captured.err

    project_dir = ws / "model"
    assert not project_dir.exists(), "a failed first build must leave no model/"

    data = csv_path.read_bytes()
    source = fp_records.Source(
        source_id="sources/customers.csv",
        kind="table",
        path=str(csv_path),
        content_hash=hashlib.sha256(data).hexdigest(),
        media_type="text/csv",
        meta={},
    )
    table_set = table_ingest.read_tables([source], repo_root=root)
    model = table_modeler.build_model(
        field(table_set, "profiles"), field(table_set, "inclusions"), repo_root=root
    )
    dmt_writer.write_project(
        model,
        str(project_dir),
        "postgres",
        str(ws / "factpull.duckdb"),
        postgres_url,
        repo_root=root,
    )
    assert (project_dir / "profiles.yml").is_file()

    env_with = dict(os.environ)
    env_with["FACTPULL_PG_PASSWORD"] = password
    r1 = subprocess.run(
        [dmt, "compile"], cwd=str(project_dir), env=env_with,
        capture_output=True, text=True, timeout=600,
    )
    assert r1.returncode == 0, "with password:\nstdout:\n" + r1.stdout + "\nstderr:\n" + r1.stderr

    env_without = dict(os.environ)
    env_without.pop("FACTPULL_PG_PASSWORD", None)
    r2 = subprocess.run(
        [dmt, "compile"], cwd=str(project_dir), env=env_without,
        capture_output=True, text=True, timeout=600,
    )
    assert r2.returncode == 0, "without password:\nstdout:\n" + r2.stdout + "\nstderr:\n" + r2.stderr