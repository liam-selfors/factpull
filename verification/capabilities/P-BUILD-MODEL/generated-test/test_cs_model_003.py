# hotdocs-criterion: sha256:475e582f4670ea386a72833ac24b7aaf46260a313a7e44fc71e034d5fc0ba67d
"""CS-MODEL-003: the real dmt accepts a postgres project whose password is
awkward, and the build stops only at the connection (dmt plan)."""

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


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def tool_root():
    gen = next(p for p in Path(build_task.__file__).resolve().parents if p.name == "gen")
    return str(gen.parent)


def real_dmt():
    # The folder of the running interpreter, links not resolved.
    path = os.path.join(os.path.dirname(sys.executable), "dmt")
    if not (os.path.isfile(path) and os.access(path, os.X_OK)):
        pytest.fail("the real dmt command is missing: no executable file " + repr(path))
    return path


def closed_port():
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    finally:
        s.close()
    return port


PASSWORD = "p'w\"x\\y#z:q{{ x }}end"


def test_cs_model_003_postgres_project_accepted_and_fails_at_plan(tmp_path, monkeypatch, capsys):
    dmt = real_dmt()
    root = tool_root()

    port = closed_port()
    encoded = urllib.parse.quote(PASSWORD, safe="")
    for ch in ("'", '"', "\\", "#", ":", "{", "}", " "):
        assert ch not in encoded
    url = "postgresql://factpull:" + encoded + "@127.0.0.1:" + str(port) + "/factpull"

    ws = tmp_path / "ws"
    sources = ws / "sources"
    sources.mkdir(parents=True)
    csv_path = sources / "customers.csv"
    csv_path.write_text("customer_id,name\n1,Alice\n2,Bob\n3,Carol\n", encoding="utf-8")
    duckdb_path = str(tmp_path / "factpull.duckdb")

    toml = (
        "[sources]\n"
        + "paths = [\"sources\"]\n"
        + "\n"
        + "[model]\n"
        + "provider = \"none\"\n"
        + "\n"
        + "[output]\n"
        + "target = \"postgres\"\n"
        + "duckdb_path = " + repr(duckdb_path) + "\n"
        + "postgres_url = " + repr(url) + "\n"
    )
    (ws / "factpull.toml").write_text(toml, encoding="utf-8")

    monkeypatch.setenv("FACTPULL_DMT", dmt)
    monkeypatch.delenv("FACTPULL_PG_PASSWORD", raising=False)
    monkeypatch.chdir(ws)

    code = build_task.main(["build", "--workspace", str(ws)], repo_root=root)
    out = capsys.readouterr()
    assert code == 1, "exit " + repr(code) + "\nstdout:\n" + out.out + "\nstderr:\n" + out.err
    assert "factpull: dmt plan failed" in out.err, out.err
    assert "dmt compile failed" not in out.err, out.err

    project_dir = ws / "model"
    assert not project_dir.exists(), "a failed first build left " + str(project_dir)

    # The model of customers.csv, written again as the build wrote it.
    data = csv_path.read_bytes()
    source = fp_records.Source(
        source_id="sources/customers.csv",
        kind="table",
        path=str(csv_path),
        content_hash=hashlib.sha256(data).hexdigest(),
        media_type="text/csv",
        meta={},
    )
    tables = table_ingest.read_tables([source], repo_root=root)
    model = table_modeler.build_model(
        field(tables, "profiles"), field(tables, "inclusions"), repo_root=root
    )
    dmt_writer.write_project(model, str(project_dir), "postgres", duckdb_path, url, repo_root=root)
    assert (project_dir / "profiles.yml").is_file()

    base_env = dict(os.environ)
    base_env.pop("FACTPULL_PG_PASSWORD", None)

    with_pw = dict(base_env)
    with_pw["FACTPULL_PG_PASSWORD"] = PASSWORD
    r1 = subprocess.run(
        [dmt, "compile"], cwd=str(project_dir), env=with_pw,
        capture_output=True, text=True, timeout=300,
    )
    assert r1.returncode == 0, (
        "compile with password exited " + repr(r1.returncode)
        + "\nstdout:\n" + r1.stdout + "\nstderr:\n" + r1.stderr
    )

    r2 = subprocess.run(
        [dmt, "compile"], cwd=str(project_dir), env=base_env,
        capture_output=True, text=True, timeout=300,
    )
    assert r2.returncode == 0, (
        "compile without password exited " + repr(r2.returncode)
        + "\nstdout:\n" + r2.stdout + "\nstderr:\n" + r2.stderr
    )