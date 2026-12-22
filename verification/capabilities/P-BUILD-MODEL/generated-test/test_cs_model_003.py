# hotdocs-criterion: sha256:e6d9549b3fa9b32643c0d854ec51a71fff5b0a0fcdb3c2b7e62f9bec0bb14e54
"""CS-MODEL-003: the real dmt accepts a postgres project whose password is
full of template and YAML hazards, and stops only at the connection."""

import json
import os
import socket
import subprocess
import sys
import urllib.parse
from pathlib import Path

import pytest

import build_task


PASSWORD = "a'b\"c\\d#e:f{{ x }}"


def _real_dmt():
    path = os.path.join(os.path.dirname(sys.executable), "dmt")
    if not os.path.isfile(path):
        pytest.fail("the real dmt command is missing: no file " + repr(path))
    if not os.access(path, os.X_OK):
        pytest.fail("the real dmt command is not executable: " + repr(path))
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


def test_cs_model_003_real_dmt_accepts_project_and_stops_at_connection(tmp_path, monkeypatch, capsys):
    dmt = _real_dmt()
    monkeypatch.setenv("FACTPULL_DMT", dmt)
    monkeypatch.delenv("FACTPULL_PG_PASSWORD", raising=False)

    port = _closed_port()
    encoded = urllib.parse.quote(PASSWORD, safe="")
    url = "postgresql://factpull:" + encoded + "@127.0.0.1:" + str(port) + "/factpull"
    # The URL carries no character that needs escaping beyond what JSON
    # escapes, and a JSON string of ASCII text is a valid TOML basic string.
    assert "$" not in url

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
        + "postgres_url = " + json.dumps(url) + "\n"
    )
    (ws / "factpull.toml").write_text(toml, encoding="utf-8")

    monkeypatch.chdir(ws)
    rc = build_task.main(["build", "--workspace", str(ws)], repo_root=_tool_root())
    out, err = capsys.readouterr()

    assert rc == 1, "exit code " + repr(rc) + "\nstdout:\n" + out + "\nstderr:\n" + err
    assert "factpull: dmt plan failed" in err, "stderr:\n" + err
    assert "dmt compile failed" not in err, "stderr:\n" + err

    model_dir = ws / "model"
    assert (model_dir / "dmt_project.yml").is_file()

    env_with = dict(os.environ)
    env_with["FACTPULL_PG_PASSWORD"] = PASSWORD
    res_with = subprocess.run(
        [dmt, "compile"], cwd=str(model_dir), env=env_with,
        capture_output=True, text=True, timeout=600,
    )
    assert res_with.returncode == 0, (
        "dmt compile with the password exited " + repr(res_with.returncode)
        + "\nstdout:\n" + res_with.stdout + "\nstderr:\n" + res_with.stderr
    )

    env_without = dict(os.environ)
    env_without.pop("FACTPULL_PG_PASSWORD", None)
    res_without = subprocess.run(
        [dmt, "compile"], cwd=str(model_dir), env=env_without,
        capture_output=True, text=True, timeout=600,
    )
    assert res_without.returncode == 0, (
        "dmt compile without the password exited " + repr(res_without.returncode)
        + "\nstdout:\n" + res_without.stdout + "\nstderr:\n" + res_without.stderr
    )