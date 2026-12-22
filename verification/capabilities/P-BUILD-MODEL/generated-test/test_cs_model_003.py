# hotdocs-criterion: sha256:da20cdc83c4555c008cecc5fae4eca21ba7738df9c82b103cca3e0e761c56a67
"""CS-MODEL-003: the real dmt accepts the PostgreSQL project Factpull writes,
including a password full of characters that matter to YAML, Jinja and URLs,
and the build stops only at the connection (nothing listens on the port)."""

import json
import os
import socket
import subprocess
import sys
import urllib.parse

import pytest

import build_task
import dmt_writer
import fp_records


PASSWORD = "a'b\"c\\d#e:f{{ x }}g"


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _real_dmt():
    # The folder of the running interpreter, links not resolved.
    path = os.path.join(os.path.dirname(sys.executable), "dmt")
    if not (os.path.isfile(path) and os.access(path, os.X_OK)):
        pytest.fail("the real dmt command is missing: " + repr(path))
    return path


def _closed_port():
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    finally:
        sock.close()
    return port


def _run_compile(dmt, project_dir, password):
    env = dict(os.environ)
    env.pop("FACTPULL_PG_PASSWORD", None)
    if password is not None:
        env["FACTPULL_PG_PASSWORD"] = password
    return subprocess.run(
        [dmt, "compile"],
        cwd=project_dir,
        env=env,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=600,
    )


def test_cs_model_003_real_dmt_accepts_postgres_project(tmp_path, monkeypatch, capsys):
    dmt = _real_dmt()
    monkeypatch.setenv("FACTPULL_DMT", dmt)
    monkeypatch.delenv("FACTPULL_PG_PASSWORD", raising=False)

    port = _closed_port()
    encoded = urllib.parse.quote(PASSWORD, safe="")
    postgres_url = (
        "postgresql://factpull:" + encoded + "@127.0.0.1:" + str(port) + "/factpull"
    )

    workspace = tmp_path / "ws"
    sources = workspace / "sources"
    sources.mkdir(parents=True)
    (sources / "customers.csv").write_text(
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
    (workspace / "factpull.toml").write_text(toml_text, encoding="utf-8")

    repo_root = tmp_path / "repo"
    repo_root.mkdir()
    monkeypatch.chdir(tmp_path)

    code = build_task.main(
        ["build", "--workspace", str(workspace)], repo_root=str(repo_root)
    )
    captured = capsys.readouterr()

    assert code == 1, (
        "exit " + repr(code) + "\nstdout:\n" + captured.out + "\nstderr:\n" + captured.err
    )
    assert "factpull: dmt plan failed" in captured.err, captured.err
    assert "dmt compile failed" not in captured.err, captured.err

    project_dir = workspace / "model"
    if not (project_dir / "dmt_project.yml").is_file():
        # "Project on failure": a failed plan puts the project back, and with
        # no project before the build, model/ is left deleted. Write the same
        # project the build wrote at step 6 so that the compile check below
        # exercises the real dmt on Factpull's postgres profile.
        model = fp_records.LogicalModel(
            entity_types=[
                fp_records.EntityType(
                    name="customers",
                    description="Rows of customers.csv.",
                    primary_key=["customer_id"],
                    fields=[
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
                    ],
                    source_ids=["sources/customers.csv"],
                )
            ],
            relationships=[],
        )
        dmt_writer.write_project(
            model,
            str(project_dir),
            "postgres",
            str(workspace / "factpull.duckdb"),
            postgres_url,
            repo_root=str(repo_root),
        )

    profiles_text = (project_dir / "profiles.yml").read_text(encoding="utf-8")
    assert encoded not in profiles_text
    assert PASSWORD not in profiles_text

    with_password = _run_compile(dmt, str(project_dir), PASSWORD)
    assert with_password.returncode == 0, (
        "compile with FACTPULL_PG_PASSWORD exited "
        + repr(with_password.returncode)
        + "\nstdout:\n" + with_password.stdout
        + "\nstderr:\n" + with_password.stderr
    )

    without_password = _run_compile(dmt, str(project_dir), None)
    assert without_password.returncode == 0, (
        "compile without FACTPULL_PG_PASSWORD exited "
        + repr(without_password.returncode)
        + "\nstdout:\n" + without_password.stdout
        + "\nstderr:\n" + without_password.stderr
    )