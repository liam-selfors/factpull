# hotdocs-criterion: sha256:89e936564b59c19c56aa11fa11553e1d526cf59b17506a51d675921b7502b11d
import os
import socket
import subprocess
import sys
import urllib.parse
from pathlib import Path

import build_task


PASSWORD = "p'w\"d\\x#y:z{{ x }}end"


def _real_dmt():
    # The folder of the running interpreter, links not resolved.
    path = os.path.join(os.path.dirname(sys.executable), "dmt")
    assert os.path.isfile(path), "real dmt command not found at " + repr(path)
    assert os.access(path, os.X_OK), "real dmt at " + repr(path) + " is not executable"
    return path


def _closed_port():
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    finally:
        s.close()
    return port


def _tool_root():
    gen = next(p for p in Path(build_task.__file__).resolve().parents if p.name == "gen")
    return str(gen.parent)


def test_cs_model_003_real_dmt_accepts_postgres_project_and_fails_at_plan(tmp_path, monkeypatch, capsys):
    dmt = _real_dmt()
    monkeypatch.setenv("FACTPULL_DMT", dmt)
    monkeypatch.delenv("FACTPULL_PG_PASSWORD", raising=False)

    port = _closed_port()
    encoded = urllib.parse.quote(PASSWORD, safe="")
    url = "postgresql://factpull_user:" + encoded + "@127.0.0.1:" + str(port) + "/factpull_db"
    # The encoded URL holds only unreserved characters and %XX, so it is safe in a TOML basic string.
    assert '"' not in url and "\\" not in url

    ws = tmp_path / "ws"
    (ws / "sources").mkdir(parents=True)
    (ws / "sources" / "customers.csv").write_text(
        "customer_id,name\n1,Alice\n2,Bob\n3,Carol\n", encoding="utf-8"
    )
    toml = (
        "[sources]\n"
        "paths = [\"sources\"]\n"
        "\n"
        "[model]\n"
        "provider = \"none\"\n"
        "\n"
        "[output]\n"
        "target = \"postgres\"\n"
        "duckdb_path = " + '"' + str(tmp_path / "factpull.duckdb").replace("\\", "/") + '"' + "\n"
        "postgres_url = " + '"' + url + '"' + "\n"
    )
    (ws / "factpull.toml").write_text(toml, encoding="utf-8")

    monkeypatch.chdir(tmp_path)
    code = build_task.main(["build", "--workspace", str(ws)], repo_root=_tool_root())
    captured = capsys.readouterr()

    assert code == 1, "exit " + repr(code) + "; stderr: " + captured.err + "; stdout: " + captured.out
    assert "factpull: dmt plan failed" in captured.err, captured.err
    assert "dmt compile failed" not in captured.err, captured.err

    model_dir = ws / "model"
    assert (model_dir / "dmt_project.yml").is_file()
    assert (model_dir / "profiles.yml").is_file()

    env_with = dict(os.environ)
    env_with["FACTPULL_PG_PASSWORD"] = PASSWORD
    r1 = subprocess.run([dmt, "compile"], cwd=str(model_dir), env=env_with,
                        capture_output=True, text=True, timeout=600)
    assert r1.returncode == 0, "with password: " + r1.stdout + r1.stderr

    env_without = dict(os.environ)
    env_without.pop("FACTPULL_PG_PASSWORD", None)
    r2 = subprocess.run([dmt, "compile"], cwd=str(model_dir), env=env_without,
                        capture_output=True, text=True, timeout=600)
    assert r2.returncode == 0, "without password: " + r2.stdout + r2.stderr