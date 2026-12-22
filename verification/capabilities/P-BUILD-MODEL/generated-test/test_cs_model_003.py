# hotdocs-criterion: sha256:eab6c20e05ec69ba5e6ebde6a376203255b164542965cc639dece86c1c7a3775
"""CS-MODEL-003: with the real dmt, a postgres build whose server is unreachable
stops at `dmt plan` (dmt accepted the project), and the written project
compiles with and without FACTPULL_PG_PASSWORD, for a password full of
characters that YAML, Jinja and URLs treat specially."""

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


PASSWORD = "a'b\"c\\d#e:f{{ x }}g"


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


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


def _tool_root():
    gen = next(p for p in Path(build_task.__file__).resolve().parents if p.name == "gen")
    return str(gen.parent)


def _write_project_like_build(project_dir, duckdb_path, postgres_url, repo_root):
    """The model a build infers from customers.csv (customer_id, name)."""
    fields = [
        fp_records.Field(name="customer_id", type="bigint", nullable=False,
                         description='From column "customer_id".', accepted_values=None),
        fp_records.Field(name="name", type="string", nullable=False,
                         description='From column "name".', accepted_values=None),
    ]
    entity = fp_records.EntityType(name="customers", description="Rows of customers.csv.",
                                   primary_key=["customer_id"], fields=fields,
                                   source_ids=["sources/customers.csv"])
    model = fp_records.LogicalModel(entity_types=[entity], relationships=[])
    dmt_writer.write_project(model, project_dir, "postgres", duckdb_path, postgres_url,
                             repo_root=repo_root)


def test_cs_model_003_postgres_password_compiles_and_build_stops_at_plan(tmp_path, monkeypatch, capsys):
    dmt = _real_dmt()
    monkeypatch.setenv("FACTPULL_DMT", dmt)
    monkeypatch.delenv("FACTPULL_PG_PASSWORD", raising=False)

    port = _closed_port()
    encoded = urllib.parse.quote(PASSWORD, safe="")
    postgres_url = "postgresql://factpull:" + encoded + "@127.0.0.1:" + str(port) + "/factpull"

    workspace = tmp_path / "ws"
    (workspace / "sources").mkdir(parents=True)
    (workspace / "sources" / "customers.csv").write_text(
        "customer_id,name\n1,Ann\n2,Bob\n3,Cy\n", encoding="utf-8")
    toml = (
        "[model]\n"
        + "provider = " + '"none"' + "\n"
        + "\n[output]\n"
        + "target = " + '"postgres"' + "\n"
        + "postgres_url = \"" + postgres_url + "\"\n"
    )
    (workspace / "factpull.toml").write_text(toml, encoding="utf-8")
    monkeypatch.chdir(workspace)

    repo_root = _tool_root()
    rc = build_task.main(["build", "--workspace", str(workspace)], repo_root=repo_root)
    captured = capsys.readouterr()

    assert rc == 1, "stdout:\n" + captured.out + "\nstderr:\n" + captured.err
    assert "factpull: dmt plan failed" in captured.err, captured.err
    assert "dmt compile failed" not in captured.err, captured.err

    project_dir = workspace / "model"
    if not (project_dir / "dmt_project.yml").is_file():
        # "Project on failure": a postgres build whose plan fails puts the
        # project back, and with no earlier project leaves model/ deleted.
        # Write the same project the build wrote, through dmt-writer.
        _write_project_like_build(str(project_dir), str(workspace / "factpull.duckdb"),
                                  postgres_url, repo_root)

    env_with = dict(os.environ)
    env_with["FACTPULL_PG_PASSWORD"] = PASSWORD
    with_var = subprocess.run([dmt, "compile"], cwd=str(project_dir), env=env_with,
                              capture_output=True, text=True, timeout=600)
    assert with_var.returncode == 0, (
        "with FACTPULL_PG_PASSWORD: exit " + str(with_var.returncode)
        + "\nstdout:\n" + with_var.stdout + "\nstderr:\n" + with_var.stderr)

    env_without = dict(os.environ)
    env_without.pop("FACTPULL_PG_PASSWORD", None)
    without_var = subprocess.run([dmt, "compile"], cwd=str(project_dir), env=env_without,
                                 capture_output=True, text=True, timeout=600)
    assert without_var.returncode == 0, (
        "without FACTPULL_PG_PASSWORD: exit " + str(without_var.returncode)
        + "\nstdout:\n" + without_var.stdout + "\nstderr:\n" + without_var.stderr)