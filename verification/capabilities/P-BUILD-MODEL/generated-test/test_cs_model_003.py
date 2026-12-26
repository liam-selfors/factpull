# hotdocs-criterion: sha256:ad569e711790fdcb362a5abc6cca27635c1be53a711b474b910a345533a64d34
import hashlib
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
import table_ingest
import table_modeler


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def tool_root():
    gen = next(p for p in Path(build_task.__file__).resolve().parents if p.name == "gen")
    return str(gen.parent)


def real_dmt():
    path = os.path.join(os.path.dirname(sys.executable), "dmt")
    if not os.path.isfile(path):
        pytest.fail("the real dmt command is missing: no file " + path)
    return path


def closed_port():
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    return port


def test_cs_model_003_postgres_password_reaches_dmt_and_fails_only_at_connection(tmp_path, monkeypatch, capsys):
    dmt = real_dmt()
    monkeypatch.setenv("FACTPULL_DMT", dmt)
    monkeypatch.delenv("FACTPULL_PG_PASSWORD", raising=False)

    port = closed_port()
    password = "p" + "'" + "w" + '"' + "d" + "\\" + "b" + "#" + "c" + ":" + "d" + "{{ x }}" + "e"
    url = (
        "postgresql://factpull:"
        + urllib.parse.quote(password, safe="")
        + "@127.0.0.1:"
        + str(port)
        + "/postgres"
    )

    ws = tmp_path / "ws"
    sources = ws / "sources"
    sources.mkdir(parents=True)
    csv_path = sources / "customers.csv"
    csv_path.write_text("customer_id,name\n1,Ann\n2,Bob\n", encoding="utf-8")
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

    root = tool_root()
    rc = build_task.main(["build", "--workspace", str(ws)], repo_root=root)
    out = capsys.readouterr()

    assert rc == 1, "stdout:\n" + out.out + "\nstderr:\n" + out.err
    assert "factpull: dmt plan failed" in out.err, out.err
    assert "dmt compile failed" not in out.err, out.err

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
    table_set = table_ingest.read_tables([source], repo_root=root)
    model = table_modeler.build_model(
        field(table_set, "profiles"), field(table_set, "inclusions"), repo_root=root
    )
    dmt_writer.write_project(model, str(project_dir), "postgres", duckdb_path, url, repo_root=root)

    env_with = dict(os.environ)
    env_with["FACTPULL_PG_PASSWORD"] = password
    with_pw = subprocess.run(
        [dmt, "compile"], cwd=str(project_dir), env=env_with,
        capture_output=True, text=True, timeout=600,
    )
    assert with_pw.returncode == 0, (
        "dmt compile with the password set exited " + str(with_pw.returncode)
        + "\nstdout:\n" + with_pw.stdout + "\nstderr:\n" + with_pw.stderr
    )

    env_without = dict(os.environ)
    env_without.pop("FACTPULL_PG_PASSWORD", None)
    without_pw = subprocess.run(
        [dmt, "compile"], cwd=str(project_dir), env=env_without,
        capture_output=True, text=True, timeout=600,
    )
    assert without_pw.returncode == 0, (
        "dmt compile without the password exited " + str(without_pw.returncode)
        + "\nstdout:\n" + without_pw.stdout + "\nstderr:\n" + without_pw.stderr
    )