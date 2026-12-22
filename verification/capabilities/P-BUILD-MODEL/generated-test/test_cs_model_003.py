# hotdocs-criterion: sha256:c2e33574a7d2491d998eb65b62c24d2175cec97edde559dbff6247597b88a5cb
import os
import socket
import subprocess
import sys
import urllib.parse
from pathlib import Path

import build_task


PASSWORD = "a'b\"c\\d#e:f{{ x }}g"


def _real_dmt():
    dmt = os.path.join(os.path.dirname(sys.executable), "dmt")
    assert os.path.isfile(dmt), "the real dmt command is missing at " + repr(dmt)
    assert os.access(dmt, os.X_OK), "the real dmt command is not executable: " + repr(dmt)
    return dmt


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


def test_cs_model_003_postgres_password_survives_and_plan_fails_at_connection(tmp_path, monkeypatch, capsys):
    dmt = _real_dmt()
    monkeypatch.setenv("FACTPULL_DMT", dmt)
    monkeypatch.delenv("FACTPULL_PG_PASSWORD", raising=False)

    # Sanity-check the password holds every required character.
    for piece in ("'", '"', "\\", "#", ":", "{{ x }}"):
        assert piece in PASSWORD

    port = _closed_port()
    encoded = urllib.parse.quote(PASSWORD, safe="")
    url = "postgresql://factpull:" + encoded + "@127.0.0.1:" + str(port) + "/factpull"
    # The percent-encoded URL holds no character that needs escaping in a TOML basic string.
    assert '"' not in url and "\\" not in url and "{" not in url and "$" not in url

    ws = tmp_path / "ws"
    ws.mkdir()
    (ws / "sources").mkdir()
    (ws / "sources" / "customers.csv").write_text(
        "customer_id,name\n1,Alice\n2,Bob\n3,Carol\n", encoding="utf-8"
    )
    toml = (
        "[sources]\n"
        + 'paths = ["sources"]\n'
        + "\n"
        + "[model]\n"
        + 'provider = "none"\n'
        + "\n"
        + "[output]\n"
        + 'target = "postgres"\n'
        + 'duckdb_path = "factpull.duckdb"\n'
        + 'postgres_url = "' + url + '"\n'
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
    assert (model_dir / "profiles.yml").is_file()

    base_env = dict(os.environ)
    base_env.pop("FACTPULL_PG_PASSWORD", None)

    with_env = dict(base_env)
    with_env["FACTPULL_PG_PASSWORD"] = PASSWORD
    r1 = subprocess.run(
        [dmt, "compile"], cwd=str(model_dir), env=with_env,
        capture_output=True, text=True, timeout=300,
    )
    assert r1.returncode == 0, "with password:\n" + r1.stdout + "\n" + r1.stderr

    r2 = subprocess.run(
        [dmt, "compile"], cwd=str(model_dir), env=base_env,
        capture_output=True, text=True, timeout=300,
    )
    assert r2.returncode == 0, "without password:\n" + r2.stdout + "\n" + r2.stderr