# hotdocs-criterion: sha256:576a1e12a089b16ac5c1a85ec8313ca1d2ffb9e410208a2c52795b2ff0ffd67d
import glob
import os
import shutil
import socket
import subprocess
import sys
import tempfile
from pathlib import Path

import pytest

import build_task


def _real_dmt():
    path = os.path.join(os.path.dirname(sys.executable), "dmt")
    if not (os.path.isfile(path) and os.access(path, os.X_OK)):
        pytest.fail("the real dmt command is missing: " + path)
    return path


def _find_pg():
    initdb = shutil.which("initdb")
    pg_ctl = shutil.which("pg_ctl")
    if initdb and pg_ctl:
        return initdb, pg_ctl
    for bindir in sorted(glob.glob("/usr/lib/postgresql/*/bin/"), reverse=True):
        i = os.path.join(bindir, "initdb")
        c = os.path.join(bindir, "pg_ctl")
        if os.path.isfile(i) and os.path.isfile(c):
            return i, c
    pytest.fail("initdb and pg_ctl not found on PATH or under /usr/lib/postgresql/*/bin/")


def _free_port():
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]
    finally:
        s.close()


@pytest.fixture
def pg_server():
    initdb, pg_ctl = _find_pg()
    d = tempfile.mkdtemp(dir="/tmp")
    env = dict(os.environ)
    env["LC_ALL"] = "C"
    try:
        r = subprocess.run(
            [initdb, "-D", d, "-U", "factpull", "-A", "trust", "-E", "UTF8", "--no-sync"],
            env=env, capture_output=True, text=True, stdin=subprocess.DEVNULL, timeout=300,
        )
        assert r.returncode == 0, "initdb failed:\n" + r.stdout + "\n" + r.stderr
        port = _free_port()
        log = os.path.join(d, "server.log")
        opts = "-h 127.0.0.1 -p " + str(port) + " -k " + d + " -F"
        r = subprocess.run(
            [pg_ctl, "-w", "-D", d, "-l", log, "-o", opts, "start"],
            env=env, capture_output=True, text=True, stdin=subprocess.DEVNULL, timeout=300,
        )
        if r.returncode != 0:
            text = ""
            if os.path.exists(log):
                with open(log, encoding="utf-8", errors="replace") as f:
                    text = f.read()
            pytest.fail("pg_ctl start failed:\n" + r.stdout + "\n" + r.stderr + "\n" + text)
        yield port
    finally:
        try:
            subprocess.run(
                [pg_ctl, "stop", "-D", d, "-m", "immediate"],
                env=env, capture_output=True, text=True, stdin=subprocess.DEVNULL, timeout=120,
            )
        except Exception:
            pass
        shutil.rmtree(d, ignore_errors=True)


def _conninfo(port):
    return "host=127.0.0.1 port=" + str(port) + " user=factpull dbname=postgres"


def _rows(port, sql):
    import psycopg

    with psycopg.connect(_conninfo(port), autocommit=True) as conn:
        with conn.cursor() as cur:
            cur.execute(sql)
            return [tuple(r) for r in cur.fetchall()]


def _exec(port, sql):
    import psycopg

    with psycopg.connect(_conninfo(port), autocommit=True) as conn:
        with conn.cursor() as cur:
            cur.execute(sql)


def _write(path, text):
    Path(path).write_bytes(text.encode("utf-8"))


def _build(capsys, repo_root, ws, *extra):
    capsys.readouterr()
    code = build_task.main(["build", "--workspace", str(ws)] + list(extra), repo_root=repo_root)
    out = capsys.readouterr()
    return code, out.out, out.err


def test_cs_model_005_postgres_rebuild_empties_and_reloads(tmp_path, monkeypatch, capsys, pg_server):
    import psycopg  # noqa: F401  (real psycopg, never faked)

    dmt = _real_dmt()
    monkeypatch.setenv("FACTPULL_DMT", dmt)
    port = pg_server

    # A repo_root without gen/: dependencies come from the tool's own copies.
    repo_root = str(tmp_path / "repo")
    os.makedirs(repo_root, exist_ok=True)

    ws = tmp_path / "ws"
    (ws / "sources").mkdir(parents=True)
    url = "postgresql://factpull@127.0.0.1:" + str(port) + "/postgres"
    _write(
        ws / "factpull.toml",
        "[model]\n"
        "provider = \"none\"\n"
        "\n"
        "[output]\n"
        "target = \"postgres\"\n"
        "postgres_url = \"" + url + "\"\n",
    )
    _write(ws / "sources" / "accounts.csv", "account_id,zone_id\n1,5\n2,6\n")
    _write(ws / "sources" / "zones.csv", "zone_id,label\n5,abc\n6,def\n")

    # First build, then the test's own table, then a forced build.
    code, out, err = _build(capsys, repo_root, ws)
    assert code == 0, "first build failed:\nSTDOUT:\n" + out + "\nSTDERR:\n" + err
    assert "Emptied" not in out

    _exec(port, "create table public.mine (x integer)")
    _exec(port, "insert into public.mine values (7)")

    code, out, err = _build(capsys, repo_root, ws, "--force")
    assert code == 0, "forced build failed:\nSTDOUT:\n" + out + "\nSTDERR:\n" + err
    assert "Emptied" not in out

    assert _rows(port, "select count(*) from public.accounts") == [(2,)]
    assert _rows(port, "select zone_id, label from public.zones order by zone_id") == [(5, "abc"), (6, "def")]
    assert _rows(port, "select count(*) from public.factpull_provenance") == [(8,)]

    # zones' label becomes numeric: the tables are emptied to apply the new model.
    _write(ws / "sources" / "zones.csv", "zone_id,label\n5,10\n6,20\n")
    code, out, err = _build(capsys, repo_root, ws)
    assert code == 0, "build after type change failed:\nSTDOUT:\n" + out + "\nSTDERR:\n" + err
    emptied = [line for line in out.splitlines() if line.startswith("Emptied 2 table(s) ")]
    assert emptied, "no 'Emptied 2 table(s) ' line in stdout:\n" + out
    assert any("accounts" in line and "zones" in line for line in emptied), emptied
    assert _rows(port, "select zone_id, label from public.zones order by zone_id") == [(5, 10), (6, 20)]
    assert _rows(port, "select count(*) from public.accounts") == [(2,)]
    assert _rows(port, "select x from public.mine") == [(7,)]

    # A view of the user's blocks the change after the tables were emptied.
    _exec(port, "create view public.v as select label from public.zones")
    _write(ws / "sources" / "zones.csv", "zone_id,label\n5,abc\n6,def\n")
    code, out, err = _build(capsys, repo_root, ws)
    assert code == 1, "expected exit 1:\nSTDOUT:\n" + out + "\nSTDERR:\n" + err
    err_lines = err.rstrip("\n").splitlines()
    assert err_lines, "stderr is empty"
    assert err_lines[-1] == "factpull: the tables are empty until the next successful build", err
    assert _rows(port, "select count(*) from public.zones") == [(0,)]

    # Without the view, the next build succeeds.
    _exec(port, "drop view public.v")
    code, out, err = _build(capsys, repo_root, ws)
    assert code == 0, "build after dropping the view failed:\nSTDOUT:\n" + out + "\nSTDERR:\n" + err
    assert _rows(port, "select zone_id, label from public.zones order by zone_id") == [(5, "abc"), (6, "def")]
    assert _rows(port, "select x from public.mine") == [(7,)]