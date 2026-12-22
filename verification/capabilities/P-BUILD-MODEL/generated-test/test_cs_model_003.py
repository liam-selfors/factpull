# hotdocs-criterion: sha256:0fc37197b65f8e5b2c96029fed0491a4291d923efe183d10c0a4d8a9279b0527
import os
import socket
import subprocess
import sys
import urllib.parse
from pathlib import Path

import build_task
import dmt_writer
import fp_records


PASSWORD = "a'b\"c\\d#e:f{{ x }}g"


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _tool_root():
    gen = next(p for p in Path(build_task.__file__).resolve().parents if p.name == "gen")
    return gen.parent


def _closed_port():
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    return port


def _toml_string(text):
    # Basic TOML string; the values used here are ASCII without quotes or backslashes.
    assert '"' not in text and "\\" not in text
    return '"' + text + '"'


def test_cs_model_003_real_dmt_accepts_project_and_stops_at_connection(tmp_path, monkeypatch, capsys):
    dmt = os.path.join(os.path.dirname(sys.executable), "dmt")
    assert os.path.isfile(dmt), "the real dmt command is missing at " + repr(dmt)
    assert os.access(dmt, os.X_OK), "the real dmt command is not executable at " + repr(dmt)

    monkeypatch.setenv("FACTPULL_DMT", dmt)
    monkeypatch.delenv("FACTPULL_PG_PASSWORD", raising=False)

    ws = tmp_path / "ws"
    (ws / "sources").mkdir(parents=True)
    (ws / "sources" / "customers.csv").write_text(
        "customer_id,name\n1,Alice\n2,Bob\n", encoding="utf-8"
    )

    port = _closed_port()
    encoded = urllib.parse.quote(PASSWORD, safe="")
    url = "postgresql://factpull:" + encoded + "@127.0.0.1:" + str(port) + "/postgres"
    duckdb_path = str(tmp_path / "factpull.duckdb")

    toml = (
        "[model]\n"
        + "provider = \"none\"\n"
        + "\n"
        + "[output]\n"
        + "target = \"postgres\"\n"
        + "postgres_url = " + _toml_string(url) + "\n"
        + "duckdb_path = " + _toml_string(duckdb_path) + "\n"
    )
    (ws / "factpull.toml").write_text(toml, encoding="utf-8")

    root = _tool_root()
    rc = build_task.main(["build", "--workspace", str(ws)], repo_root=str(root))
    out, err = capsys.readouterr()

    assert rc == 1, "exit " + repr(rc) + "\nstdout:\n" + out + "\nstderr:\n" + err
    assert "factpull: dmt plan failed" in err, err
    assert "dmt compile failed" not in err, err

    model_dir = ws / "model"
    if not (model_dir / "profiles.yml").is_file():
        # The build puts the project back after a failed plan; with no
        # project before the build, model/ is left deleted. Write the same
        # project the build wrote, through the component that wrote it.
        model = fp_records.model_from_dict(
            {
                "entity_types": [
                    {
                        "name": "customers",
                        "description": "Rows of customers.csv.",
                        "primary_key": ["customer_id"],
                        "fields": [
                            {"name": "customer_id", "type": "bigint", "nullable": False,
                             "description": 'From column "customer_id".', "accepted_values": None},
                            {"name": "name", "type": "string", "nullable": False,
                             "description": 'From column "name".', "accepted_values": None},
                        ],
                        "source_ids": ["sources/customers.csv"],
                    }
                ],
                "relationships": [],
            }
        )
        dmt_writer.write_project(model, str(model_dir), "postgres", duckdb_path, url, repo_root=str(root))

    assert (model_dir / "profiles.yml").is_file()
    assert PASSWORD not in (model_dir / "profiles.yml").read_text(encoding="utf-8")

    env_with = dict(os.environ)
    env_with["FACTPULL_PG_PASSWORD"] = PASSWORD
    r1 = subprocess.run(
        [dmt, "compile"], cwd=str(model_dir), env=env_with,
        capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=600,
    )
    assert r1.returncode == 0, "with password: exit " + repr(r1.returncode) + "\n" + r1.stdout + "\n" + r1.stderr

    env_without = dict(os.environ)
    env_without.pop("FACTPULL_PG_PASSWORD", None)
    r2 = subprocess.run(
        [dmt, "compile"], cwd=str(model_dir), env=env_without,
        capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=600,
    )
    assert r2.returncode == 0, "without password: exit " + repr(r2.returncode) + "\n" + r2.stdout + "\n" + r2.stderr