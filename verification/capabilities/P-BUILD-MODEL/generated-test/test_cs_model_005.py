# hotdocs-criterion: sha256:19446b93e1f7ea4cd70557cfa7a6e75d041c5e20ba25d0de75c66636ae557dae
import glob
import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile

import pytest

import build_task


def _find_pg_tool(name):
    found = shutil.which(name)
    if found:
        return found
    matches = sorted(glob.glob("/usr/lib/postgresql/*/bin/" + name))
    if matches:
        return matches[-1]
    return None


def _free_port():
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]
    finally:
        s.close()


@pytest.fixture
def pg_server():
    initdb = _find_pg_tool("initdb")
    pg_ctl = _find_pg_tool("pg_ctl")
    if not initdb or not pg_ctl:
        pytest.fail("initdb and pg_ctl were not found on PATH or under /usr/lib/postgresql/*/bin/")
    env = dict(os.environ)
    env["LC_ALL"] = "C"
    data_dir = tempfile.mkdtemp(dir="/tmp")
    started = False
    try:
        r = subprocess.run(
            [initdb, "-D", data_dir, "-U", "factpull", "-A", "trust", "-E", "UTF8", "--no-sync"],
            env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, timeout=300,
        )
        assert r.returncode == 0, "initdb failed: " + r.stdout + r.stderr
        port = _free_port()
        opts = "-h 127.0.0.1 -p " + str(port) + " -k " + data_dir + " -F"
        log_path = os.path.join(data_dir, "server.log")
        r = subprocess.run(
            [pg_ctl, "-D", data_dir, "-w", "-o", opts, "-l", log_path, "start"],
            env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, timeout=300,
        )
        started = True
        if r.returncode != 0:
            log = ""
            try:
                with open(log_path, encoding="utf-8", errors="replace") as f:
                    log = f.read()
            except OSError:
                pass
            pytest.fail("pg_ctl start failed: " + r.stdout + r.stderr + log)
        yield port
    finally:
        if started:
            subprocess.run(
                [pg_ctl, "-D", data_dir, "-m", "immediate", "stop"],
                env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, timeout=120,
            )
        shutil.rmtree(data_dir, ignore_errors=True)


def _write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="") as f:
        f.write(text)


def _build(capsys, ws, *extra):
    capsys.readouterr()
    rc = build_task.main(["build", "--workspace", ws] + list(extra))
    out, err = capsys.readouterr()
    return rc, out, err


def _rows(port, sql):
    import psycopg

    with psycopg.connect(host="127.0.0.1", port=port, user="factpull", dbname="postgres",
                         autocommit=True) as conn:
        with conn.cursor() as cur:
            cur.execute(sql)
            return [tuple(r) for r in cur.fetchall()]


def _execute(port, sql):
    import psycopg

    with psycopg.connect(host="127.0.0.1", port=port, user="factpull", dbname="postgres",
                         autocommit=True) as conn:
        with conn.cursor() as cur:
            cur.execute(sql)


def test_cs_model_005_postgres_rebuild_empties_only_when_needed(pg_server, tmp_path, capsys, monkeypatch):
    import psycopg  # noqa: F401  (real psycopg is required; an ImportError fails the test)

    dmt = os.path.join(os.path.dirname(sys.executable), "dmt")
    assert os.path.isfile(dmt), "real dmt command not found at " + dmt
    monkeypatch.setenv("FACTPULL_DMT", dmt)

    port = pg_server
    ws = str(tmp_path / "ws")
    os.makedirs(ws)
    url = "postgresql://factpull@127.0.0.1:" + str(port) + "/postgres"
    toml = (
        "[model]\n"
        "provider = \"none\"\n"
        "\n"
        "[output]\n"
        "target = \"postgres\"\n"
        "postgres_url = " + json.dumps(url) + "\n"
    )
    _write(os.path.join(ws, "factpull.toml"), toml)
    accounts = os.path.join(ws, "sources", "accounts.csv")
    zones = os.path.join(ws, "sources", "zones.csv")
    _write(accounts, "account_id,zone_id\n1,5\n2,6\n")
    _write(zones, "zone_id,label\n5,abc\n6,def\n")

    # First build
    rc, out, err = _build(capsys, ws)
    assert rc == 0, out + err
    assert "Emptied" not in out

    _execute(port, "create table public.mine (x integer)")
    _execute(port, "insert into public.mine values (7)")

    rc, out, err = _build(capsys, ws, "--force")
    assert rc == 0, out + err
    assert "Emptied" not in out
    assert _rows(port, "select count(*) from public.accounts") == [(2,)]
    assert _rows(port, "select zone_id, label from public.zones order by zone_id") == [(5, "abc"), (6, "def")]
    assert _rows(port, "select count(*) from public.factpull_provenance") == [(8,)]

    # Label becomes a number: the tables are emptied before apply
    _write(zones, "zone_id,label\n5,10\n6,20\n")
    rc, out, err = _build(capsys, ws)
    assert rc == 0, out + err
    emptied = [line for line in out.splitlines() if line.startswith("Emptied 2 table(s) ")]
    assert emptied, out
    assert "accounts" in emptied[0]
    assert "zones" in emptied[0]
    assert _rows(port, "select zone_id, label from public.zones order by zone_id") == [(5, 10), (6, 20)]
    assert _rows(port, "select count(*) from public.accounts") == [(2,)]
    assert _rows(port, "select x from public.mine") == [(7,)]

    # A view blocks the type change: apply fails after emptying
    _execute(port, "create view public.v as select label from public.zones")
    _write(zones, "zone_id,label\n5,abc\n6,def\n")
    rc, out, err = _build(capsys, ws)
    assert rc == 1, out + err
    err_lines = err.rstrip("\n").splitlines()
    assert err_lines, out + err
    assert err_lines[-1] == "factpull: the tables are empty until the next successful build"
    assert _rows(port, "select count(*) from public.zones") == [(0,)]

    # Drop the view and build again
    _execute(port, "drop view public.v")
    rc, out, err = _build(capsys, ws)
    assert rc == 0, out + err
    assert _rows(port, "select zone_id, label from public.zones order by zone_id") == [(5, "abc"), (6, "def")]
    assert _rows(port, "select x from public.mine") == [(7,)]