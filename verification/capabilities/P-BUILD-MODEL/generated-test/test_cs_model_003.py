# hotdocs-criterion: sha256:2f63a09a658629ff65827dd0ed6e4dfb3160951f64e1f862be374004ef2c41b2
import os
import socket
import subprocess
import sys
import urllib.parse
from pathlib import Path

import build_task


def _tool_root():
    gen = next(p for p in Path(build_task.__file__).resolve().parents if p.name == "gen")
    return str(gen.parent)


def _free_closed_port():
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    finally:
        s.close()
    return port


def test_cs_model_003_real_dmt_postgres_password_reaches_plan(tmp_path, monkeypatch, capsys):
    # The real dmt: next to the running interpreter, links not resolved.
    dmt = os.path.join(os.path.dirname(sys.executable), "dmt")
    assert os.path.isfile(dmt), "real dmt not found at " + dmt
    assert os.access(dmt, os.X_OK), "real dmt not executable at " + dmt
    monkeypatch.setenv("FACTPULL_DMT", dmt)
    monkeypatch.delenv("FACTPULL_PG_PASSWORD", raising=False)

    password = "pa'ss" + '"' + "wo" + "\\" + "rd#1:2{{ x }}"
    assert "'" in password and '"' in password and "\\" in password
    assert "#" in password and ":" in password and "{{ x }}" in password
    encoded = urllib.parse.quote(password, safe="")

    port = _free_closed_port()
    url = "postgresql://factpull:" + encoded + "@127.0.0.1:" + str(port) + "/factpull"

    ws = tmp_path / "ws"
    sources = ws / "sources"
    sources.mkdir(parents=True)
    (sources / "customers.csv").write_text(
        "customer_id,name\n1,Alice\n2,Bob\n3,Carol\n", encoding="utf-8"
    )
    toml = (
        "[model]\n"
        + "provider = \"none\"\n"
        + "\n"
        + "[output]\n"
        + "target = \"postgres\"\n"
        + "postgres_url = \"" + url + "\"\n"
    )
    (ws / "factpull.toml").write_text(toml, encoding="utf-8")
    monkeypatch.chdir(ws)

    code = build_task.main(["build", "--workspace", str(ws)], repo_root=_tool_root())
    captured = capsys.readouterr()

    assert code == 1, "exit " + repr(code) + "\nstdout:\n" + captured.out + "\nstderr:\n" + captured.err
    assert "factpull: dmt plan failed" in captured.err, captured.err
    assert "dmt compile failed" not in captured.err, captured.err

    model_dir = ws / "model"
    assert (model_dir / "dmt_project.yml").is_file()

    env_with = dict(os.environ)
    env_with["FACTPULL_PG_PASSWORD"] = password
    r1 = subprocess.run(
        [dmt, "compile"], cwd=str(model_dir), env=env_with,
        capture_output=True, text=True, timeout=600,
    )
    assert r1.returncode == 0, "with password:\n" + r1.stdout + "\n" + r1.stderr

    env_without = dict(os.environ)
    env_without.pop("FACTPULL_PG_PASSWORD", None)
    r2 = subprocess.run(
        [dmt, "compile"], cwd=str(model_dir), env=env_without,
        capture_output=True, text=True, timeout=600,
    )
    assert r2.returncode == 0, "without password:\n" + r2.stdout + "\n" + r2.stderr