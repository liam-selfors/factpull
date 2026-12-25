# hotdocs-criterion: sha256:801d98131cd9a09dfc54a3662cba8b7920903a67452595f5e7827e707af7c993
import hashlib
import os
import socket
import subprocess
import sys
import urllib.parse

import build_task
import dmt_writer
import fp_records
import table_ingest
import table_modeler


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


PASSWORD = "p'w\"q\\r#s:t{{ x }}u"


def _real_dmt():
    path = os.path.join(os.path.dirname(sys.executable), "dmt")
    assert os.path.isfile(path), "the real dmt command is missing: " + repr(path)
    assert os.access(path, os.X_OK), "the real dmt command is not executable: " + repr(path)
    return path


def _closed_port():
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    return port


def test_cs_model_003_real_dmt_accepts_project_and_stops_at_connection(tmp_path, monkeypatch, capsys):
    dmt = _real_dmt()
    monkeypatch.setenv("FACTPULL_DMT", dmt)
    monkeypatch.delenv("FACTPULL_PG_PASSWORD", raising=False)

    repo_root = tmp_path / "repo"
    repo_root.mkdir()

    port = _closed_port()
    encoded = urllib.parse.quote(PASSWORD, safe="")
    url = "postgresql://factpull:" + encoded + "@127.0.0.1:" + str(port) + "/postgres"
    assert '"' not in url and "\\" not in url and "$" not in url

    ws = tmp_path / "ws"
    sources = ws / "sources"
    sources.mkdir(parents=True)
    csv_bytes = b"customer_id,name\n1,Alice\n2,Bob\n3,Carol\n"
    (sources / "customers.csv").write_bytes(csv_bytes)
    toml = (
        "[sources]\n"
        + "paths = [\"sources\"]\n"
        + "\n"
        + "[model]\n"
        + "provider = \"none\"\n"
        + "\n"
        + "[output]\n"
        + "target = \"postgres\"\n"
        + "duckdb_path = \"factpull.duckdb\"\n"
        + "postgres_url = \"" + url + "\"\n"
    )
    (ws / "factpull.toml").write_text(toml, encoding="utf-8")

    rc = build_task.main(["build", "--workspace", str(ws)], repo_root=str(repo_root))
    out, err = capsys.readouterr()
    assert rc == 1, "stdout:\n" + out + "\nstderr:\n" + err
    assert "factpull: dmt plan failed" in err, err
    assert "dmt compile failed" not in err, err

    model_dir = ws / "model"
    assert not model_dir.exists(), "a failed first build left model/ behind"

    source = fp_records.Source(
        source_id="sources/customers.csv",
        kind="table",
        path=str(sources / "customers.csv"),
        content_hash=hashlib.sha256(csv_bytes).hexdigest(),
        media_type="text/csv",
        meta={},
    )
    tables = table_ingest.read_tables([source], repo_root=str(repo_root))
    model = table_modeler.build_model(
        field(tables, "profiles"), field(tables, "inclusions"), repo_root=str(repo_root)
    )
    dmt_writer.write_project(
        model,
        str(model_dir),
        "postgres",
        str(ws / "factpull.duckdb"),
        url,
        repo_root=str(repo_root),
    )

    env_with = dict(os.environ)
    env_with["FACTPULL_PG_PASSWORD"] = PASSWORD
    r1 = subprocess.run(
        [dmt, "compile"], cwd=str(model_dir), env=env_with,
        capture_output=True, text=True, timeout=600,
    )
    assert r1.returncode == 0, "with password:\nstdout:\n" + r1.stdout + "\nstderr:\n" + r1.stderr

    env_without = dict(os.environ)
    env_without.pop("FACTPULL_PG_PASSWORD", None)
    r2 = subprocess.run(
        [dmt, "compile"], cwd=str(model_dir), env=env_without,
        capture_output=True, text=True, timeout=600,
    )
    assert r2.returncode == 0, "without password:\nstdout:\n" + r2.stdout + "\nstderr:\n" + r2.stderr