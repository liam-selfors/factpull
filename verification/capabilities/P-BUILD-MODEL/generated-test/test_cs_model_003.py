# hotdocs-criterion: sha256:eef55c6603110b89821eabb92fd29a630fb9af935bd34aa7c6eddbe9b1171971
"""CS-MODEL-003: the real dmt accepts a postgres project whose password is
hostile to templates and YAML, and stops only at the connection."""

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


def tool_root():
    gen = next(p for p in Path(build_task.__file__).resolve().parents if p.name == "gen")
    return str(gen.parent)


def real_dmt():
    path = os.path.join(os.path.dirname(sys.executable), "dmt")
    assert os.path.isfile(path), "the real dmt is missing: " + repr(path)
    assert os.access(path, os.X_OK), "the real dmt is not executable: " + repr(path)
    return path


def closed_port():
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    return port


def test_cs_model_003_real_dmt_accepts_project_and_stops_at_connection(tmp_path, monkeypatch, capsys):
    dmt = real_dmt()
    monkeypatch.setenv("FACTPULL_DMT", dmt)
    monkeypatch.delenv("FACTPULL_PG_PASSWORD", raising=False)

    for ch in ("'", '"', "\\", "#", ":", "{{ x }}"):
        assert ch in PASSWORD

    port = closed_port()
    url = ("postgresql://factpull:" + urllib.parse.quote(PASSWORD, safe="")
           + "@127.0.0.1:" + str(port) + "/postgres")

    ws = tmp_path / "ws"
    (ws / "sources").mkdir(parents=True)
    csv_text = "customer_id,name\n1,Ann\n2,Bob\n"
    csv_path = ws / "sources" / "customers.csv"
    csv_path.write_text(csv_text, encoding="utf-8")
    duckdb_path = str(ws / "factpull.duckdb")
    toml = (
        "[sources]\n"
        + "paths = [\"sources\"]\n"
        + "\n[model]\n"
        + "provider = \"none\"\n"
        + "\n[output]\n"
        + "target = \"postgres\"\n"
        + "duckdb_path = " + json.dumps(duckdb_path) + "\n"
        + "postgres_url = " + json.dumps(url) + "\n"
    )
    (ws / "factpull.toml").write_text(toml, encoding="utf-8")
    monkeypatch.chdir(ws)

    root = tool_root()
    capsys.readouterr()
    rc = build_task.main(["build", "--workspace", str(ws)], repo_root=root)
    out, err = capsys.readouterr()

    assert rc == 1, "exit " + repr(rc) + "\nstdout:\n" + out + "\nstderr:\n" + err
    assert "factpull: dmt plan failed" in err, err
    assert "dmt compile failed" not in err, err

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
    table_set = table_ingest.read_tables([source], repo_root=root)
    model = table_modeler.build_model(
        field(table_set, "profiles"), field(table_set, "inclusions"), repo_root=root
    )
    paths = dmt_writer.write_project(
        model, str(project_dir), "postgres", duckdb_path, url, repo_root=root
    )
    assert len(paths) == 3
    assert (project_dir / "profiles.yml").is_file()

    env_with = dict(os.environ)
    env_with["FACTPULL_PG_PASSWORD"] = PASSWORD
    r1 = subprocess.run([dmt, "compile"], cwd=str(project_dir), env=env_with,
                        capture_output=True, text=True, timeout=600)
    assert r1.returncode == 0, ("compile with password exited " + repr(r1.returncode)
                                + "\nstdout:\n" + r1.stdout + "\nstderr:\n" + r1.stderr)

    env_without = dict(os.environ)
    env_without.pop("FACTPULL_PG_PASSWORD", None)
    r2 = subprocess.run([dmt, "compile"], cwd=str(project_dir), env=env_without,
                        capture_output=True, text=True, timeout=600)
    assert r2.returncode == 0, ("compile without password exited " + repr(r2.returncode)
                                + "\nstdout:\n" + r2.stdout + "\nstderr:\n" + r2.stderr)