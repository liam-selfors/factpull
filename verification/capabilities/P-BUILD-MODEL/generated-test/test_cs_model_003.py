# hotdocs-criterion: sha256:900d49bf8a031258d4a56fb80cda7aec217664e2f473ac0b25e5a5754142513f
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


PASSWORD = "p'w\"d\\x#y:z{{ x }}end"


def _free_closed_port():
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    finally:
        s.close()
    return port


def test_cs_model_003_real_dmt_accepts_postgres_project_and_fails_only_at_connection(
    tmp_path, monkeypatch, capsys
):
    # The real dmt, beside the running interpreter, links not resolved.
    dmt = os.path.join(os.path.dirname(sys.executable), "dmt")
    assert os.path.isfile(dmt), "the real dmt command is missing: " + dmt
    assert os.access(dmt, os.X_OK), "the real dmt command is not executable: " + dmt
    monkeypatch.setenv("FACTPULL_DMT", dmt)
    monkeypatch.delenv("FACTPULL_PG_PASSWORD", raising=False)

    port = _free_closed_port()
    encoded = urllib.parse.quote(PASSWORD, safe="")
    url = "postgresql://factpull:" + encoded + "@127.0.0.1:" + str(port) + "/factpull"
    assert "'" not in url and '"' not in url and "\\" not in url

    ws = tmp_path / "ws"
    (ws / "sources").mkdir(parents=True)
    csv_path = ws / "sources" / "customers.csv"
    csv_path.write_text("customer_id,name\n1,Ann\n2,Bob\n3,Cy\n", encoding="utf-8")
    toml = (
        "[model]\n"
        + "provider = " + repr("none") + "\n"
        + "\n[output]\n"
        + "target = " + repr("postgres") + "\n"
        + "postgres_url = " + repr(url) + "\n"
    )
    (ws / "factpull.toml").write_text(toml, encoding="utf-8")
    monkeypatch.chdir(ws)

    repo_root = str(tmp_path)
    rc = build_task.main(["build", "--workspace", str(ws)], repo_root=repo_root)
    captured = capsys.readouterr()
    assert rc == 1, "stdout:\n" + captured.out + "\nstderr:\n" + captured.err
    assert "factpull: dmt plan failed" in captured.err, captured.err
    assert "dmt compile failed" not in captured.err, captured.err

    project_dir = ws / "model"
    assert not os.path.exists(project_dir), "a failed first build must leave no model/"

    # Write the same project again with dmt-writer's write_project.
    content = csv_path.read_bytes()
    source = fp_records.source_from_dict(
        {
            "source_id": "sources/customers.csv",
            "kind": "table",
            "path": str(csv_path),
            "content_hash": hashlib.sha256(content).hexdigest(),
            "media_type": "text/csv",
            "meta": {},
        }
    )
    table_set = table_ingest.read_tables([source], repo_root=repo_root)
    model = table_modeler.build_model(
        field(table_set, "profiles"), field(table_set, "inclusions"), repo_root=repo_root
    )
    paths = dmt_writer.write_project(
        model, str(project_dir), "postgres", str(ws / "factpull.duckdb"), url, repo_root=repo_root
    )
    assert len(paths) == 3
    assert os.path.isfile(project_dir / "profiles.yml")

    base_env = dict(os.environ)
    base_env.pop("FACTPULL_PG_PASSWORD", None)

    with_pw = dict(base_env)
    with_pw["FACTPULL_PG_PASSWORD"] = PASSWORD
    r1 = subprocess.run(
        [dmt, "compile"], cwd=str(project_dir), env=with_pw,
        capture_output=True, text=True, timeout=600,
    )
    assert r1.returncode == 0, "stdout:\n" + r1.stdout + "\nstderr:\n" + r1.stderr

    r2 = subprocess.run(
        [dmt, "compile"], cwd=str(project_dir), env=base_env,
        capture_output=True, text=True, timeout=600,
    )
    assert r2.returncode == 0, "stdout:\n" + r2.stdout + "\nstderr:\n" + r2.stderr