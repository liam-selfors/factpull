# hotdocs-criterion: sha256:b549bc675654a8552806d6f8259a92a9d4e7ee26918bf8ab3f26e34c792ef8a7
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


PASSWORD = "p'w\"q\\r#s:t{{ x }}u"


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def tool_root():
    gen = next(p for p in Path(build_task.__file__).resolve().parents if p.name == "gen")
    return str(gen.parent)


def real_dmt():
    path = os.path.join(os.path.dirname(sys.executable), "dmt")
    assert os.path.isfile(path), "the real dmt command is missing: " + path
    assert os.access(path, os.X_OK), "the real dmt command is not executable: " + path
    return path


def closed_port():
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    return port


def toml_str(text):
    return json.dumps(text)


def test_cs_model_003_real_dmt_accepts_project_and_stops_at_connection(tmp_path, monkeypatch, capsys):
    dmt = real_dmt()
    monkeypatch.setenv("FACTPULL_DMT", dmt)
    monkeypatch.delenv("FACTPULL_PG_PASSWORD", raising=False)
    root = tool_root()

    port = closed_port()
    url = (
        "postgresql://factpull:"
        + urllib.parse.quote(PASSWORD, safe="")
        + "@127.0.0.1:"
        + str(port)
        + "/factpull"
    )

    ws = tmp_path / "ws"
    sources = ws / "sources"
    sources.mkdir(parents=True)
    csv_path = sources / "customers.csv"
    csv_path.write_text("customer_id,name\n1,Alice\n2,Bob\n", encoding="utf-8")
    duckdb_path = str(tmp_path / "factpull.duckdb")
    toml = (
        "[sources]\n"
        + "paths = [\"sources\"]\n"
        + "\n[model]\n"
        + "provider = \"none\"\n"
        + "\n[output]\n"
        + "target = \"postgres\"\n"
        + "duckdb_path = " + toml_str(duckdb_path) + "\n"
        + "postgres_url = " + toml_str(url) + "\n"
    )
    (ws / "factpull.toml").write_text(toml, encoding="utf-8")
    monkeypatch.chdir(ws)

    code = build_task.main(["build", "--workspace", str(ws)], repo_root=root)
    out = capsys.readouterr()
    assert code == 1, out.out + out.err
    assert "factpull: dmt plan failed" in out.err, out.err
    assert "dmt compile failed" not in out.err, out.err

    project_dir = ws / "model"
    assert not project_dir.exists(), "a failed first build left " + str(project_dir)

    import hashlib

    content_hash = hashlib.sha256(csv_path.read_bytes()).hexdigest()
    source = fp_records.source_from_dict({
        "source_id": "sources/customers.csv",
        "kind": "table",
        "path": str(csv_path),
        "content_hash": content_hash,
        "media_type": "text/csv",
        "meta": {},
    })
    table_set = table_ingest.read_tables([source], repo_root=root)
    model = table_modeler.build_model(
        field(table_set, "profiles"), field(table_set, "inclusions"), repo_root=root
    )
    dmt_writer.write_project(model, str(project_dir), "postgres", duckdb_path, url, repo_root=root)
    assert (project_dir / "profiles.yml").is_file()

    env_with = dict(os.environ)
    env_with["FACTPULL_PG_PASSWORD"] = PASSWORD
    r1 = subprocess.run(
        [dmt, "compile"], cwd=str(project_dir), env=env_with,
        capture_output=True, text=True, timeout=600,
    )
    assert r1.returncode == 0, r1.stdout + r1.stderr

    env_without = dict(os.environ)
    env_without.pop("FACTPULL_PG_PASSWORD", None)
    r2 = subprocess.run(
        [dmt, "compile"], cwd=str(project_dir), env=env_without,
        capture_output=True, text=True, timeout=600,
    )
    assert r2.returncode == 0, r2.stdout + r2.stderr