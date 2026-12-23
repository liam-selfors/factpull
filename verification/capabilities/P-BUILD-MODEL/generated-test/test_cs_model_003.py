# hotdocs-criterion: sha256:78b21950a7ac769d5136469d2d3327710f6da0f6845b6e430c3bc38c9fceb13d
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


PASSWORD = "p'w\"d\\x#y:z{{ x }}"


def _repo_root():
    gen = next(p for p in Path(build_task.__file__).resolve().parents if p.name == "gen")
    return str(gen.parent)


def _closed_port():
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    return port


def _customers_model():
    fields = [
        fp_records.Field(
            name="customer_id",
            type="bigint",
            nullable=False,
            description='From column "customer_id".',
            accepted_values=None,
        ),
        fp_records.Field(
            name="name",
            type="string",
            nullable=False,
            description='From column "name".',
            accepted_values=None,
        ),
    ]
    entity = fp_records.EntityType(
        name="customers",
        description="Rows of customers.csv.",
        primary_key=["customer_id"],
        fields=fields,
        source_ids=["sources/customers.csv"],
    )
    return fp_records.LogicalModel(entity_types=[entity], relationships=[])


def test_cs_model_003_real_dmt_accepts_project_and_stops_at_connection(tmp_path, monkeypatch, capsys):
    dmt = os.path.join(os.path.dirname(sys.executable), "dmt")
    assert os.path.isfile(dmt), "the real dmt command is missing at " + dmt
    monkeypatch.setenv("FACTPULL_DMT", dmt)
    monkeypatch.delenv("FACTPULL_PG_PASSWORD", raising=False)

    port = _closed_port()
    encoded = urllib.parse.quote(PASSWORD, safe="")
    url = "postgresql://factpull:" + encoded + "@127.0.0.1:" + str(port) + "/postgres"

    ws = tmp_path / "ws"
    (ws / "sources").mkdir(parents=True)
    (ws / "sources" / "customers.csv").write_text(
        "customer_id,name\n1,Ann\n2,Bob\n", encoding="utf-8"
    )
    toml = (
        "[model]\n"
        + "provider = \"none\"\n"
        + "\n[output]\n"
        + "target = \"postgres\"\n"
        + "postgres_url = " + json.dumps(url) + "\n"
    )
    (ws / "factpull.toml").write_text(toml, encoding="utf-8")
    monkeypatch.chdir(ws)

    repo_root = _repo_root()
    code = build_task.main(["build", "--workspace", str(ws)], repo_root=repo_root)
    out, err = capsys.readouterr()
    assert code == 1, "stdout:\n" + out + "\nstderr:\n" + err
    assert "factpull: dmt plan failed" in err, err
    assert "dmt compile failed" not in err, err

    project_dir = ws / "model"
    assert not project_dir.exists()

    dmt_writer.write_project(
        _customers_model(),
        str(project_dir),
        "postgres",
        str(ws / "factpull.duckdb"),
        url,
        repo_root=repo_root,
    )

    env_with = dict(os.environ)
    env_with["FACTPULL_PG_PASSWORD"] = PASSWORD
    r1 = subprocess.run(
        [dmt, "compile"], cwd=str(project_dir), env=env_with,
        capture_output=True, text=True, timeout=600,
    )
    assert r1.returncode == 0, "stdout:\n" + r1.stdout + "\nstderr:\n" + r1.stderr

    env_without = dict(os.environ)
    env_without.pop("FACTPULL_PG_PASSWORD", None)
    r2 = subprocess.run(
        [dmt, "compile"], cwd=str(project_dir), env=env_without,
        capture_output=True, text=True, timeout=600,
    )
    assert r2.returncode == 0, "stdout:\n" + r2.stdout + "\nstderr:\n" + r2.stderr