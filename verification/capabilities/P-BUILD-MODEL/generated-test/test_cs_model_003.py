# hotdocs-criterion: sha256:a18a884e2f16afa54a779b37f8a64422eeb9a4aa2ba3843b29866a7aba653661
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


PASSWORD = "a'b\"c\\d#e:f{{ x }}g"


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _repo_root():
    parents = [p for p in Path(build_task.__file__).resolve().parents if p.name == "gen"]
    if parents:
        return str(parents[0].parent)
    return "."


def _closed_port():
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    return port


def test_cs_model_003_postgres_plan_fails_at_connection_and_compile_accepts_password(
    tmp_path, monkeypatch, capsys
):
    dmt = os.path.join(os.path.dirname(sys.executable), "dmt")
    assert os.path.isfile(dmt), "the real dmt command is missing at " + dmt
    monkeypatch.setenv("FACTPULL_DMT", dmt)
    monkeypatch.delenv("FACTPULL_PG_PASSWORD", raising=False)

    repo_root = _repo_root()

    ws = tmp_path / "ws"
    (ws / "sources").mkdir(parents=True)
    csv_path = ws / "sources" / "customers.csv"
    csv_path.write_text("customer_id,name\n1,Alice\n2,Bob\n", encoding="utf-8")

    port = _closed_port()
    encoded = urllib.parse.quote(PASSWORD, safe="")
    postgres_url = "postgresql://factpull:" + encoded + "@127.0.0.1:" + str(port) + "/factpull"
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
        "postgres_url = " + json.dumps(postgres_url) + "\n"
    )
    (ws / "factpull.toml").write_text(toml, encoding="utf-8")

    monkeypatch.chdir(ws)
    rc = build_task.main(["build", "--workspace", str(ws)], repo_root=repo_root)
    captured = capsys.readouterr()
    err = captured.err

    assert rc == 1, "stdout:\n" + captured.out + "\nstderr:\n" + err
    assert "factpull: dmt plan failed" in err, err
    assert "dmt compile failed" not in err, err

    project_dir = ws / "model"
    assert not project_dir.exists(), "a failed first build left model/ behind"

    data = csv_path.read_bytes()
    source = fp_records.Source(
        source_id="sources/customers.csv",
        kind="table",
        path=str(csv_path),
        content_hash=hashlib.sha256(data).hexdigest(),
        media_type="text/csv",
        meta={},
    )
    table_set = table_ingest.read_tables([source], repo_root=repo_root)
    model = table_modeler.build_model(
        field(table_set, "profiles"), field(table_set, "inclusions"), repo_root=repo_root
    )
    dmt_writer.write_project(
        model, str(project_dir), "postgres", duckdb_path, postgres_url, repo_root=repo_root
    )
    assert (project_dir / "profiles.yml").is_file()

    env_with = dict(os.environ)
    env_with["FACTPULL_PG_PASSWORD"] = PASSWORD
    r1 = subprocess.run(
        [dmt, "compile"], cwd=str(project_dir), env=env_with,
        capture_output=True, text=True, timeout=600,
    )
    assert r1.returncode == 0, "with password:\n" + r1.stdout + "\n" + r1.stderr

    env_without = dict(os.environ)
    env_without.pop("FACTPULL_PG_PASSWORD", None)
    r2 = subprocess.run(
        [dmt, "compile"], cwd=str(project_dir), env=env_without,
        capture_output=True, text=True, timeout=600,
    )
    assert r2.returncode == 0, "without password:\n" + r2.stdout + "\n" + r2.stderr