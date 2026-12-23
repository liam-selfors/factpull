# hotdocs-criterion: sha256:708ede1117c66b0b23815f736664f1cf03cf98b5863b9193f68ad28520d7d6f1
"""CS-MODEL-003: with the real dmt, a postgres build whose server is unreachable
fails at `dmt plan`, not at `dmt compile`, and the project dmt-writer writes for
a password full of quoting and template characters compiles with and without
FACTPULL_PG_PASSWORD."""

import hashlib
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


PASSWORD = "a'b\"c\\d#e:f{{ x }}g"


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _tool_root():
    gen = next(p for p in Path(build_task.__file__).resolve().parents if p.name == "gen")
    return str(gen.parent)


def _real_dmt():
    path = os.path.join(os.path.dirname(sys.executable), "dmt")
    if not os.path.isfile(path):
        pytest.fail("the real dmt command is missing: no file " + path)
    return path


def _closed_port():
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    finally:
        sock.close()
    return port


def test_cs_model_003_plan_fails_at_connection_and_project_compiles(tmp_path, monkeypatch, capsys):
    dmt = _real_dmt()
    monkeypatch.setenv("FACTPULL_DMT", dmt)
    monkeypatch.delenv("FACTPULL_PG_PASSWORD", raising=False)

    repo_root = _tool_root()

    port = _closed_port()
    encoded = urllib.parse.quote(PASSWORD, safe="")
    # The password is percent-encoded, so the URL holds none of its raw characters.
    for ch in ("'", '"', "\\", "#", "{", "}", " "):
        assert ch not in encoded
    postgres_url = "postgresql://factpull:" + encoded + "@127.0.0.1:" + str(port) + "/postgres"

    ws = tmp_path / "ws"
    sources = ws / "sources"
    sources.mkdir(parents=True)
    csv_path = sources / "customers.csv"
    csv_bytes = b"customer_id,name\n1,Alice\n2,Bob\n3,Carol\n"
    csv_path.write_bytes(csv_bytes)

    duckdb_path = str(tmp_path / "factpull.duckdb")
    toml = (
        "[model]\n"
        + "provider = " + repr("none") + "\n"
        + "\n"
        + "[output]\n"
        + "target = " + repr("postgres") + "\n"
        + "duckdb_path = " + repr(duckdb_path) + "\n"
        + "postgres_url = " + repr(postgres_url) + "\n"
    )
    (ws / "factpull.toml").write_text(toml, encoding="utf-8")

    monkeypatch.chdir(ws)

    rc = build_task.main(["build", "--workspace", str(ws)], repo_root=repo_root)
    captured = capsys.readouterr()
    err = captured.err

    assert rc == 1, "exit " + repr(rc) + "\nstdout:\n" + captured.out + "\nstderr:\n" + err
    assert "factpull: dmt plan failed" in err, err
    assert "dmt compile failed" not in err, err

    project_dir = ws / "model"
    assert not project_dir.exists(), "a failed first build left " + str(project_dir)

    # Write the same project again with dmt-writer, for the model of customers.csv.
    source = fp_records.Source(
        source_id="sources/customers.csv",
        kind="table",
        path=str(csv_path),
        content_hash=hashlib.sha256(csv_bytes).hexdigest(),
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

    with_env = dict(os.environ)
    with_env["FACTPULL_PG_PASSWORD"] = PASSWORD
    result = subprocess.run(
        [dmt, "compile"], cwd=str(project_dir), env=with_env,
        capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=600,
    )
    assert result.returncode == 0, (
        "dmt compile with FACTPULL_PG_PASSWORD exited " + repr(result.returncode)
        + "\nstdout:\n" + result.stdout + "\nstderr:\n" + result.stderr
    )

    without_env = dict(os.environ)
    without_env.pop("FACTPULL_PG_PASSWORD", None)
    result = subprocess.run(
        [dmt, "compile"], cwd=str(project_dir), env=without_env,
        capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=600,
    )
    assert result.returncode == 0, (
        "dmt compile without FACTPULL_PG_PASSWORD exited " + repr(result.returncode)
        + "\nstdout:\n" + result.stdout + "\nstderr:\n" + result.stderr
    )