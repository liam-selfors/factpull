# hotdocs-criterion: sha256:fac5e44878f1c7013d04473cdcd483cd882892677bbb699a1271583a2c7e93e8
"""CS-MODEL-003: the real dmt accepts a postgres project whose password holds
quotes, a backslash, '#', ':' and template text, and stops only at the
connection."""

import os
import socket
import subprocess
import sys
import urllib.parse
from pathlib import Path

import build_task


PASSWORD = "a'b\"c\\d#e:f{{ x }}g"


def _real_dmt():
    path = os.path.join(os.path.dirname(sys.executable), "dmt")
    assert os.path.isfile(path), "the real dmt command is missing at " + path
    assert os.access(path, os.X_OK), "the real dmt command is not executable: " + path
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


def test_cs_model_003_postgres_password_compiles_and_stops_at_connection(
    tmp_path, monkeypatch, capsys
):
    dmt = _real_dmt()

    # The password must hold every awkward character the criterion names.
    for piece in ("'", '"', "\\", "#", ":", "{{ x }}"):
        assert piece in PASSWORD

    port = _closed_port()
    encoded = urllib.parse.quote(PASSWORD, safe="")
    url = "postgresql://factpull:" + encoded + "@127.0.0.1:" + str(port) + "/factpull"
    # Percent-encoding leaves nothing that needs escaping in a TOML literal string.
    assert "'" not in url and "$" not in url

    ws = tmp_path / "ws"
    (ws / "sources").mkdir(parents=True)
    toml_text = (
        "[model]\n"
        + "provider = " + repr("none") + "\n"
        + "\n"
        + "[output]\n"
        + "target = " + repr("postgres") + "\n"
        + "postgres_url = " + repr(url) + "\n"
    )
    (ws / "factpull.toml").write_text(toml_text, encoding="utf-8")
    (ws / "sources" / "customers.csv").write_text(
        "customer_id,name\n1,Ada\n2,Grace\n3,Linus\n", encoding="utf-8"
    )

    monkeypatch.setenv("FACTPULL_DMT", dmt)
    monkeypatch.delenv("FACTPULL_PG_PASSWORD", raising=False)
    monkeypatch.chdir(ws)

    code = build_task.main(["build", "--workspace", str(ws)], repo_root=_tool_root())
    captured = capsys.readouterr()

    assert code == 1, (
        "expected exit 1, got " + repr(code)
        + "\nstdout:\n" + captured.out + "\nstderr:\n" + captured.err
    )
    assert "factpull: dmt plan failed" in captured.err, captured.err
    assert "dmt compile failed" not in captured.err, captured.err

    model_dir = ws / "model"
    assert (model_dir / "dmt_project.yml").is_file()
    assert (model_dir / "profiles.yml").is_file()

    env_with = dict(os.environ)
    env_with["FACTPULL_PG_PASSWORD"] = PASSWORD
    with_pw = subprocess.run(
        [dmt, "compile"],
        cwd=str(model_dir),
        env=env_with,
        capture_output=True,
        text=True,
        timeout=600,
    )
    assert with_pw.returncode == 0, (
        "dmt compile with the password set exited " + repr(with_pw.returncode)
        + "\nstdout:\n" + with_pw.stdout + "\nstderr:\n" + with_pw.stderr
    )

    env_without = dict(os.environ)
    env_without.pop("FACTPULL_PG_PASSWORD", None)
    without_pw = subprocess.run(
        [dmt, "compile"],
        cwd=str(model_dir),
        env=env_without,
        capture_output=True,
        text=True,
        timeout=600,
    )
    assert without_pw.returncode == 0, (
        "dmt compile without the password exited " + repr(without_pw.returncode)
        + "\nstdout:\n" + without_pw.stdout + "\nstderr:\n" + without_pw.stderr
    )