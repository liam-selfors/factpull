# hotdocs-criterion: sha256:0a0d22868e7a1c0f6165fa63d5edbf272b6c9b8aed30907a3b1849f13823d602
import json
import os
import socket
import subprocess
import sys
import urllib.parse
from pathlib import Path

import build_task


PASSWORD = "p'w\"d\\x#y:z{{ x }}end"


def _tool_root():
    gen = next(p for p in Path(build_task.__file__).resolve().parents if p.name == "gen")
    return str(gen.parent)


def _real_dmt():
    dmt = os.path.join(os.path.dirname(sys.executable), "dmt")
    assert os.path.isfile(dmt), "real dmt not found at " + dmt
    assert os.access(dmt, os.X_OK), "real dmt at " + dmt + " is not executable"
    return dmt


def _closed_port():
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    finally:
        s.close()
    return port


def test_cs_model_003_postgres_password_template_compiles_and_plan_stops_at_connection(
    tmp_path, monkeypatch, capsys
):
    dmt = _real_dmt()
    monkeypatch.setenv("FACTPULL_DMT", dmt)
    monkeypatch.delenv("FACTPULL_PG_PASSWORD", raising=False)

    # The password holds every character the criterion asks for.
    for ch in ("'", '"', "\\", "#", ":", "{{ x }}"):
        assert ch in PASSWORD

    port = _closed_port()
    encoded = urllib.parse.quote(PASSWORD, safe="")
    url = (
        "postgresql://factpull:" + encoded + "@127.0.0.1:" + str(port) + "/factpull"
    )

    ws = tmp_path / "ws"
    (ws / "sources").mkdir(parents=True)
    (ws / "sources" / "customers.csv").write_text(
        "customer_id,name\n1,Ada\n2,Grace\n3,Linus\n", encoding="utf-8"
    )
    toml = (
        "[model]\n"
        + "provider = \"none\"\n"
        + "\n"
        + "[output]\n"
        + "target = \"postgres\"\n"
        + "postgres_url = "
        + json.dumps(url)
        + "\n"
    )
    (ws / "factpull.toml").write_text(toml, encoding="utf-8")

    monkeypatch.chdir(ws)
    code = build_task.main(["build", "--workspace", str(ws)], repo_root=_tool_root())
    captured = capsys.readouterr()

    assert code == 1, "stdout:\n" + captured.out + "\nstderr:\n" + captured.err
    assert "factpull: dmt plan failed" in captured.err, captured.err
    assert "dmt compile failed" not in captured.err, captured.err

    model_dir = ws / "model"
    assert (model_dir / "dmt_project.yml").is_file()

    env_with = dict(os.environ)
    env_with["FACTPULL_PG_PASSWORD"] = PASSWORD
    r1 = subprocess.run(
        [dmt, "compile"],
        cwd=str(model_dir),
        env=env_with,
        capture_output=True,
        text=True,
        timeout=600,
    )
    assert r1.returncode == 0, "stdout:\n" + r1.stdout + "\nstderr:\n" + r1.stderr

    env_without = dict(os.environ)
    env_without.pop("FACTPULL_PG_PASSWORD", None)
    r2 = subprocess.run(
        [dmt, "compile"],
        cwd=str(model_dir),
        env=env_without,
        capture_output=True,
        text=True,
        timeout=600,
    )
    assert r2.returncode == 0, "stdout:\n" + r2.stdout + "\nstderr:\n" + r2.stderr