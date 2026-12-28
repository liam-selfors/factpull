# hotdocs-criterion: sha256:c05cc7005c9b6298c8585ffc38cd0ae5fab9e7bdcff09b8cd5ac3c52153de2aa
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


def _closed_port():
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    return port


def test_cs_model_003_real_dmt_accepts_postgres_project_and_fails_only_at_connection(
    tmp_path, monkeypatch, capsys
):
    # The real dmt, beside the running interpreter, links not resolved.
    dmt = os.path.join(os.path.dirname(sys.executable), "dmt")
    assert os.path.isfile(dmt), "the real dmt command is missing at " + dmt
    monkeypatch.setenv("FACTPULL_DMT", dmt)
    monkeypatch.delenv("FACTPULL_PG_PASSWORD", raising=False)

    repo_root = _tool_root()

    password = "a'b\"c\\d#e:f{{ x }}g"
    encoded = urllib.parse.quote(password, safe="")
    port = _closed_port()
    url = "postgresql://factpull:" + encoded + "@127.0.0.1:" + str(port) + "/postgres"

    ws = tmp_path / "ws"
    (ws / "sources").mkdir(parents=True)
    csv_path = ws / "sources" / "customers.csv"
    csv_path.write_text("customer_id,name\n1,Ada\n2,Bob\n", encoding="utf-8")
    duckdb_path = str(tmp_path / "factpull.duckdb")
    toml = (
        "[sources]\n"
        + 'paths = ["sources"]\n'
        + "\n[model]\n"
        + 'provider = "none"\n'
        + "\n[output]\n"
        + 'target = "postgres"\n'
        + "duckdb_path = " + json.dumps(duckdb_path) + "\n"
        + "postgres_url = " + json.dumps(url) + "\n"
    )
    (ws / "factpull.toml").write_text(toml, encoding="utf-8")

    code = build_task.main(["build", "--workspace", str(ws)], repo_root=repo_root)
    out = capsys.readouterr()
    assert code == 1, "stdout:\n" + out.out + "\nstderr:\n" + out.err
    assert "factpull: dmt plan failed" in out.err, out.err
    assert "dmt compile failed" not in out.err, out.err

    project_dir = ws / "model"
    assert not project_dir.exists(), "a failed first build left model/ behind"

    # Write the same project again, for the model of customers.csv.
    content_hash = hashlib.sha256(csv_path.read_bytes()).hexdigest()
    source = fp_records.Source(
        source_id="sources/customers.csv",
        kind="table",
        path=str(csv_path),
        content_hash=content_hash,
        media_type="text/csv",
        meta={},
    )
    table_set = table_ingest.read_tables([source], repo_root=repo_root)
    model = table_modeler.build_model(
        field(table_set, "profiles"), field(table_set, "inclusions"), repo_root=repo_root
    )
    dmt_writer.write_project(
        model, str(project_dir), "postgres", duckdb_path, url, repo_root=repo_root
    )
    assert (project_dir / "dmt_project.yml").is_file()

    env_with = dict(os.environ)
    env_with["FACTPULL_PG_PASSWORD"] = password
    r1 = subprocess.run(
        [dmt, "compile"], cwd=str(project_dir), env=env_with,
        capture_output=True, text=True, timeout=600,
    )
    assert r1.returncode == 0, "stdout:\n" + r1.stdout + "\nstderr:\n" + r1.stderr

    env_without = dict(os.environ)
    env_without.pop("FACTPULL_PG_PASSWORD", None)
    r2 = subprocess.run(
        [dmt, "compile"], cwd=str(project_dir), env=env_without,
        capture_output=True, text=True, timeout=600,
    )
    assert r2.returncode == 0, "stdout:\n" + r2.stdout + "\nstderr:\n" + r2.stderr