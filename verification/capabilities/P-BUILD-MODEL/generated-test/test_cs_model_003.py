# hotdocs-criterion: sha256:6ac036bf738d3deedcd943fda539343abe598f9f6c76239dff397c19601196ab
import os
import socket
import subprocess
import sys
import urllib.parse
from pathlib import Path

import build_task


PASSWORD = "a'b\"c\\d#e:f{{ x }}"


def _real_dmt():
    path = os.path.join(os.path.dirname(sys.executable), "dmt")
    assert os.path.isfile(path), "real dmt command not found at " + path
    assert os.access(path, os.X_OK), "real dmt command not executable at " + path
    return path


def _closed_port():
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    return port


def _tool_root():
    gen = next(p for p in Path(build_task.__file__).resolve().parents if p.name == "gen")
    return str(gen.parent)


def _toml_str(value):
    out = '"'
    for ch in value:
        if ch == "\\":
            out += "\\\\"
        elif ch == '"':
            out += '\\"'
        else:
            out += ch
    return out + '"'


def test_cs_model_003_real_dmt_accepts_postgres_project_and_fails_only_at_connection(
    tmp_path, monkeypatch, capsys
):
    dmt = _real_dmt()
    monkeypatch.setenv("FACTPULL_DMT", dmt)
    monkeypatch.delenv("FACTPULL_PG_PASSWORD", raising=False)

    port = _closed_port()
    encoded = urllib.parse.quote(PASSWORD, safe="")
    postgres_url = (
        "postgresql://factpull:" + encoded + "@127.0.0.1:" + str(port) + "/factpull"
    )

    ws = tmp_path / "ws"
    (ws / "sources").mkdir(parents=True)
    (ws / "sources" / "customers.csv").write_text(
        "customer_id,name\n1,Ann\n2,Bob\n3,Cy\n", encoding="utf-8"
    )
    toml = (
        "[sources]\n"
        + "paths = [\"sources\"]\n"
        + "\n[model]\n"
        + "provider = \"none\"\n"
        + "\n[output]\n"
        + "target = \"postgres\"\n"
        + "postgres_url = "
        + _toml_str(postgres_url)
        + "\n"
    )
    (ws / "factpull.toml").write_text(toml, encoding="utf-8")
    monkeypatch.chdir(ws)

    capsys.readouterr()
    code = build_task.main(["build", "--workspace", str(ws)], repo_root=_tool_root())
    captured = capsys.readouterr()

    assert code == 1, "stdout:\n" + captured.out + "\nstderr:\n" + captured.err
    assert "factpull: dmt plan failed" in captured.err, captured.err
    assert "dmt compile failed" not in captured.err, captured.err

    model_dir = ws / "model"
    assert (model_dir / "dmt_project.yml").is_file()
    assert (model_dir / "profiles.yml").is_file()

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