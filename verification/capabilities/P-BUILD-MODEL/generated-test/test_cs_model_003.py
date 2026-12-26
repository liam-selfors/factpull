# hotdocs-criterion: sha256:a5317dc54ec8173316aaeece07b21a774b47fb0802a6d97b346b99fd02830890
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
import fp_config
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


def _run_dmt(dmt, cwd, env):
    return subprocess.run(
        [dmt, "compile"],
        cwd=cwd,
        env=env,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=600,
    )


def test_cs_model_003_real_dmt_accepts_project_and_stops_at_connection(tmp_path, monkeypatch, capsys):
    dmt = os.path.join(os.path.dirname(sys.executable), "dmt")
    assert os.path.isfile(dmt) and os.access(dmt, os.X_OK), (
        "the real dmt command is missing at " + dmt
    )
    monkeypatch.setenv("FACTPULL_DMT", dmt)
    monkeypatch.delenv("FACTPULL_PG_PASSWORD", raising=False)

    port = _closed_port()
    password = "a'b\"c\\d#e:f{{ x }}g"
    encoded = urllib.parse.quote(password, safe="")
    url = "postgresql://factpull:" + encoded + "@127.0.0.1:" + str(port) + "/factpull"

    ws = tmp_path / "ws"
    (ws / "sources").mkdir(parents=True)
    csv_text = "customer_id,name\n1,Alice\n2,Bob\n"
    (ws / "sources" / "customers.csv").write_text(csv_text, encoding="utf-8")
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

    tool_root = _tool_root()
    code = build_task.main(["build", "--workspace", str(ws)], repo_root=tool_root)
    captured = capsys.readouterr()
    assert code == 1, "stdout:\n" + captured.out + "\nstderr:\n" + captured.err
    assert "factpull: dmt plan failed" in captured.err, captured.err
    assert "dmt compile failed" not in captured.err, captured.err

    config = fp_config.load_config(str(ws))
    output = field(config, "output")
    project_dir = field(output, "project_dir")
    assert not os.path.exists(project_dir), "a failed first build left " + project_dir

    # The model of customers.csv, as the build infers it.
    csv_path = ws / "sources" / "customers.csv"
    source = fp_records.source_from_dict({
        "source_id": "sources/customers.csv",
        "kind": "table",
        "path": str(csv_path),
        "content_hash": hashlib.sha256(csv_path.read_bytes()).hexdigest(),
        "media_type": "text/csv",
        "meta": {},
    })
    table_set = table_ingest.read_tables([source], repo_root=tool_root)
    model = table_modeler.build_model(
        field(table_set, "profiles"), field(table_set, "inclusions"), repo_root=tool_root
    )
    dmt_writer.write_project(
        model, project_dir, "postgres", field(output, "duckdb_path"), url, repo_root=tool_root
    )

    env_with = dict(os.environ)
    env_with["FACTPULL_PG_PASSWORD"] = password
    result = _run_dmt(dmt, project_dir, env_with)
    assert result.returncode == 0, (
        "with password: exit " + str(result.returncode)
        + "\nstdout:\n" + result.stdout + "\nstderr:\n" + result.stderr
    )

    env_without = dict(os.environ)
    env_without.pop("FACTPULL_PG_PASSWORD", None)
    result = _run_dmt(dmt, project_dir, env_without)
    assert result.returncode == 0, (
        "without password: exit " + str(result.returncode)
        + "\nstdout:\n" + result.stdout + "\nstderr:\n" + result.stderr
    )