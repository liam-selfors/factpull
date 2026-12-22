# hotdocs-criterion: sha256:db33a97f8bb45d06c71b2b6c9e66597c28fb74f939f4d025923d1cd581948d61
import json
import os
import socket
import subprocess
import sys
import urllib.parse
from pathlib import Path

import pytest

import build_task


PASSWORD = "a'b\"c\\d#e:f{{ x }}g"


def _real_dmt():
    path = os.path.join(os.path.dirname(sys.executable), "dmt")
    if not os.path.isfile(path):
        pytest.fail("the real dmt command is missing at " + path)
    return path


def _closed_port():
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    sock.bind(("127.0.0.1", 0))
    port = sock.getsockname()[1]
    sock.close()
    return port


def _tool_root():
    gen = next(p for p in Path(build_task.__file__).resolve().parents if p.name == "gen")
    return str(gen.parent)


def test_cs_model_003_real_dmt_accepts_project_and_fails_only_at_connection(tmp_path, monkeypatch, capsys):
    dmt = _real_dmt()
    monkeypatch.setenv("FACTPULL_DMT", dmt)
    monkeypatch.delenv("FACTPULL_PG_PASSWORD", raising=False)

    port = _closed_port()
    encoded = urllib.parse.quote(PASSWORD, safe="")
    url = "postgresql://factpull:" + encoded + "@127.0.0.1:" + str(port) + "/factpull"

    ws = tmp_path / "ws"
    (ws / "sources").mkdir(parents=True)
    (ws / "sources" / "customers.csv").write_text(
        "customer_id,name\n1,Ann\n2,Bob\n3,Cy\n", encoding="utf-8"
    )
    toml = (
        "[sources]\n"
        + "paths = [\"sources\"]\n"
        + "\n"
        + "[model]\n"
        + "provider = \"none\"\n"
        + "\n"
        + "[output]\n"
        + "target = \"postgres\"\n"
        + "postgres_url = " + json.dumps(url) + "\n"
    )
    (ws / "factpull.toml").write_text(toml, encoding="utf-8")

    rc = build_task.main(["build", "--workspace", str(ws)], repo_root=_tool_root())
    captured = capsys.readouterr()
    err = captured.err

    assert rc == 1, "stdout:\n" + captured.out + "\nstderr:\n" + err
    assert "factpull: dmt plan failed" in err, err
    assert "dmt compile failed" not in err, err

    model_dir = ws / "model"
    assert (model_dir / "profiles.yml").is_file()

    env_with = dict(os.environ)
    env_with["FACTPULL_PG_PASSWORD"] = PASSWORD
    result_with = subprocess.run(
        [dmt, "compile"], cwd=str(model_dir), env=env_with,
        capture_output=True, text=True, timeout=600,
    )
    assert result_with.returncode == 0, (
        "with password: stdout:\n" + result_with.stdout + "\nstderr:\n" + result_with.stderr
    )

    env_without = dict(os.environ)
    env_without.pop("FACTPULL_PG_PASSWORD", None)
    result_without = subprocess.run(
        [dmt, "compile"], cwd=str(model_dir), env=env_without,
        capture_output=True, text=True, timeout=600,
    )
    assert result_without.returncode == 0, (
        "without password: stdout:\n" + result_without.stdout + "\nstderr:\n" + result_without.stderr
    )