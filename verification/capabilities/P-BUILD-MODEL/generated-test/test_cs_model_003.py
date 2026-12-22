# hotdocs-criterion: sha256:f92fb075a310368f402cba3179aabd89a010762b978fe70e17e7fa6a8a65bcc7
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


PASSWORD = "a'b\"c\\d#e:f{{ x }}g"


def _repo_root():
    gen = next(p for p in Path(build_task.__file__).resolve().parents if p.name == "gen")
    return str(gen.parent)


def _real_dmt():
    dmt = os.path.join(os.path.dirname(sys.executable), "dmt")
    if not (os.path.isfile(dmt) and os.access(dmt, os.X_OK)):
        pytest.fail("the real dmt command is missing: no executable file " + repr(dmt))
    return dmt


def _closed_port():
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    return port


def _customers_model():
    customer_id = fp_records.Field(
        name="customer_id",
        type="bigint",
        nullable=False,
        description='From column "customer_id".',
        accepted_values=None,
    )
    name = fp_records.Field(
        name="name",
        type="string",
        nullable=True,
        description='From column "name".',
        accepted_values=None,
    )
    entity = fp_records.EntityType(
        name="customers",
        description="Rows of customers.csv.",
        primary_key=["customer_id"],
        fields=[customer_id, name],
        source_ids=["sources/customers.csv"],
    )
    return fp_records.LogicalModel(entity_types=[entity], relationships=[])


def test_cs_model_003_real_dmt_accepts_project_and_stops_at_connection(tmp_path, monkeypatch, capsys):
    dmt = _real_dmt()
    repo_root = _repo_root()

    monkeypatch.setenv("FACTPULL_DMT", dmt)
    monkeypatch.delenv("FACTPULL_PG_PASSWORD", raising=False)

    port = _closed_port()
    encoded = urllib.parse.quote(PASSWORD, safe="")
    postgres_url = "postgresql://factpull:" + encoded + "@127.0.0.1:" + str(port) + "/postgres"

    ws = tmp_path / "ws"
    (ws / "sources").mkdir(parents=True)
    (ws / "sources" / "customers.csv").write_text(
        "customer_id,name\n1,Alice\n2,Bob\n", encoding="utf-8"
    )
    toml_text = (
        "[model]\n"
        + 'provider = "none"\n'
        + "\n"
        + "[output]\n"
        + 'target = "postgres"\n'
        + "postgres_url = " + json.dumps(postgres_url) + "\n"
    )
    (ws / "factpull.toml").write_text(toml_text, encoding="utf-8")

    monkeypatch.chdir(ws)
    code = build_task.main(["build", "--workspace", str(ws)], repo_root=repo_root)
    captured = capsys.readouterr()

    assert code == 1, "stdout:\n" + captured.out + "\nstderr:\n" + captured.err
    assert "factpull: dmt plan failed" in captured.err, captured.err
    assert "dmt compile failed" not in captured.err, captured.err

    project_dir = ws / "model"
    assert not project_dir.exists(), "a failed first build must leave no model/"

    dmt_writer.write_project(
        _customers_model(),
        str(project_dir),
        "postgres",
        str(ws / "factpull.duckdb"),
        postgres_url,
        repo_root=repo_root,
    )
    assert (project_dir / "dmt_project.yml").is_file()

    env_with = dict(os.environ)
    env_with["FACTPULL_PG_PASSWORD"] = PASSWORD
    result = subprocess.run(
        [dmt, "compile"], cwd=str(project_dir), env=env_with,
        capture_output=True, text=True, timeout=600,
    )
    assert result.returncode == 0, (
        "with password: stdout:\n" + result.stdout + "\nstderr:\n" + result.stderr
    )

    env_without = dict(os.environ)
    env_without.pop("FACTPULL_PG_PASSWORD", None)
    result = subprocess.run(
        [dmt, "compile"], cwd=str(project_dir), env=env_without,
        capture_output=True, text=True, timeout=600,
    )
    assert result.returncode == 0, (
        "without password: stdout:\n" + result.stdout + "\nstderr:\n" + result.stderr
    )