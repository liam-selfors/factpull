# hotdocs-criterion: sha256:900784b866fb94138a422b5976653553fd3d42d1ff11c974ebd60f7887f9a6c7
import os
import socket
import subprocess
import sys
import urllib.parse
from pathlib import Path

import build_task


PASSWORD = "a'b\"c\\d#e:f{{ x }}g"


def _tool_root():
    gen = next(p for p in Path(build_task.__file__).resolve().parents if p.name == "gen")
    return str(gen.parent)


def _closed_port():
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    return port


def test_cs_model_003_postgres_password_compiles_and_stops_at_connection(tmp_path, monkeypatch, capsys):
    dmt = os.path.join(os.path.dirname(sys.executable), "dmt")
    assert os.path.isfile(dmt), "real dmt command not found at " + dmt
    assert os.access(dmt, os.X_OK), "real dmt command is not executable: " + dmt

    port = _closed_port()
    encoded = urllib.parse.quote(PASSWORD, safe="")
    url = "postgresql://factpull:" + encoded + "@127.0.0.1:" + str(port) + "/factpull_db"
    # The encoded URL holds no quote, backslash, brace or dollar sign.
    assert "'" not in url and '"' not in url and "\\" not in url
    assert "{" not in url and "$" not in url

    ws = tmp_path / "ws"
    (ws / "sources").mkdir(parents=True)
    (ws / "sources" / "customers.csv").write_text(
        "customer_id,name\n1,Alice\n2,Bob\n3,Carol\n", encoding="utf-8"
    )
    toml = (
        "[model]\n"
        + "provider = \"none\"\n"
        + "\n"
        + "[output]\n"
        + "target = \"postgres\"\n"
        + "postgres_url = '" + url + "'\n"
    )
    (ws / "factpull.toml").write_text(toml, encoding="utf-8")

    monkeypatch.setenv("FACTPULL_DMT", dmt)
    monkeypatch.delenv("FACTPULL_PG_PASSWORD", raising=False)
    monkeypatch.chdir(tmp_path)

    rc = build_task.main(["build", "--workspace", str(ws)], repo_root=_tool_root())
    out, err = capsys.readouterr()

    assert rc == 1, "stdout:\n" + out + "\nstderr:\n" + err
    assert "factpull: dmt plan failed" in err, err
    assert "dmt compile failed" not in err, err

    model_dir = ws / "model"
    assert (model_dir / "dmt_project.yml").is_file()

    env_with = dict(os.environ)
    env_with["FACTPULL_PG_PASSWORD"] = PASSWORD
    r1 = subprocess.run(
        [dmt, "compile"], cwd=str(model_dir), env=env_with,
        capture_output=True, text=True, timeout=600,
    )
    assert r1.returncode == 0, "stdout:\n" + r1.stdout + "\nstderr:\n" + r1.stderr

    env_without = dict(os.environ)
    env_without.pop("FACTPULL_PG_PASSWORD", None)
    r2 = subprocess.run(
        [dmt, "compile"], cwd=str(model_dir), env=env_without,
        capture_output=True, text=True, timeout=600,
    )
    assert r2.returncode == 0, "stdout:\n" + r2.stdout + "\nstderr:\n" + r2.stderr