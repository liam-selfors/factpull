# hotdocs-criterion: sha256:6fc82599ebce316518cc213b804418fe2b4c0384670d9b5a85b8e98254368b2f
import glob
import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
from pathlib import Path

import pytest

import build_task

import psycopg


def _tool_root():
    gen = next(p for p in Path(build_task.__file__).resolve().parents if p.name == "gen")
    return str(gen.parent)


def _find_pg_bins():
    initdb = shutil.which("initdb")
    pg_ctl = shutil.which("pg_ctl")
    if initdb and pg_ctl:
        return initdb, pg_ctl
    for bindir in sorted(glob.glob("/usr/lib/postgresql/*/bin/"), reverse=True):
        i = os.path.join(bindir, "initdb")
        c = os.path.join(bindir, "pg_ctl")
        if os.path.isfile(i) and os.path.isfile(c):
            return i, c
    pytest.fail("initdb and pg_ctl not found (PATH or /usr/lib/postgresql/*/bin/)")


def _free_port():
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    return port


@pytest.fixture
def pg_server():
    initdb, pg_ctl = _find_pg_bins()
    data_dir = tempfile.mkdtemp(dir="/tmp")
    env = dict(os.environ)
    env["LC_ALL"] = "C"
    port = _free_port()
    started = False
    try:
        r = subprocess.run(
            [initdb, "-D", data_dir, "-U", "factpull", "-A", "trust", "-E", "UTF8", "--no-sync"],
            env=env, capture_output=True, text=True,
        )
        if r.returncode != 0:
            pytest.fail("initdb failed: " + r.stdout + r.stderr)
        log_path = os.path.join(data_dir, "server.log")
        opts = "-h 127.0.0.1 -p " + str(port) + " -k " + data_dir + " -F"
        r = subprocess.run(
            [pg_ctl, "-D", data_dir, "-w", "-l", log_path, "-o", opts, "start"],
            env=env, capture_output=True, text=True,
        )
        started = True
        if r.returncode != 0:
            log = ""
            if os.path.exists(log_path):
                with open(log_path, encoding="utf-8", errors="replace") as f:
                    log = f.read()
            pytest.fail("pg_ctl start failed: " + r.stdout + r.stderr + log)
        yield port
    finally:
        if started:
            subprocess.run(
                [pg_ctl, "-D", data_dir, "-m", "immediate", "-w", "stop"],
                env=env, capture_output=True, text=True,
            )
        shutil.rmtree(data_dir, ignore_errors=True)


def _connect(port):
    return psycopg.connect(
        "host=127.0.0.1 port=" + str(port) + " user=factpull dbname=postgres",
        autocommit=True,
    )


def _rows(port, sql):
    with _connect(port) as conn:
        with conn.cursor() as cur:
            cur.execute(sql)
            return [tuple(r) for r in cur.fetchall()]


def _execute(port, sql):
    with _connect(port) as conn:
        with conn.cursor() as cur:
            cur.execute(sql)


def _write(path, text):
    Path(path).write_bytes(text.encode("utf-8"))


def _run_build(capsys, args, repo_root):
    capsys.readouterr()
    code = build_task.main(args, repo_root=repo_root)
    captured = capsys.readouterr()
    return code, captured.out, captured.err


def test_cs_model_005(tmp_path, monkeypatch, capsys, pg_server):
    port = pg_server
    dmt = os.path.join(os.path.dirname(sys.executable), "dmt")
    if not os.path.isfile(dmt):
        pytest.fail("real dmt not found at " + dmt)
    monkeypatch.setenv("FACTPULL_DMT", dmt)

    repo_root = _tool_root()

    ws = tmp_path / "ws"
    sources = ws / "sources"
    sources.mkdir(parents=True)
    url = "postgresql://factpull@127.0.0.1:" + str(port) + "/postgres"
    toml = (
        "[sources]\n"
        "paths = [\"sources\"]\n"
        "\n"
        "[model]\n"
        "provider = \"none\"\n"
        "\n"
        "[output]\n"
        "target = \"postgres\"\n"
        "postgres_url = " + json.dumps(url) + "\n"
        "duckdb_path = " + json.dumps(str(tmp_path / "factpull.duckdb")) + "\n"
    )
    _write(ws / "factpull.toml", toml)
    _write(sources / "accounts.csv", "account_id,zone_id\n1,5\n2,6\n")
    _write(sources / "zones.csv", "zone_id,label\n5,abc\n6,def\n")

    build_args = ["build", "--workspace", str(ws)]

    # First build
    code, out, err = _run_build(capsys, build_args, repo_root)
    assert code == 0, out + err
    assert "Emptied" not in out

    _execute(port, "create table public.mine (x integer)")
    _execute(port, "insert into public.mine values (7)")

    code, out, err = _run_build(capsys, build_args + ["--force"], repo_root)
    assert code == 0, out + err
    assert "Emptied" not in out

    assert _rows(port, "select count(*) from public.accounts") == [(2,)]
    assert _rows(port, "select zone_id, label from public.zones order by zone_id") == [(5, "abc"), (6, "def")]
    assert _rows(port, "select count(*) from public.factpull_provenance") == [(8,)]

    # Labels become numbers
    _write(sources / "zones.csv", "zone_id,label\n5,10\n6,20\n")
    code, out, err = _run_build(capsys, build_args, repo_root)
    assert code == 0, out + err
    emptied = [line for line in out.splitlines() if line.startswith("Emptied 2 table(s) ")]
    assert emptied, out
    assert any("accounts" in line and "zones" in line for line in emptied), out
    assert _rows(port, "select zone_id, label from public.zones order by zone_id") == [(5, 10), (6, 20)]
    assert _rows(port, "select count(*) from public.accounts") == [(2,)]
    assert _rows(port, "select x from public.mine") == [(7,)]

    # A view blocks the change after the tables are emptied
    _execute(port, "create view public.v as select label from public.zones")
    _write(sources / "zones.csv", "zone_id,label\n5,abc\n6,def\n")
    code, out, err = _run_build(capsys, build_args, repo_root)
    assert code == 1, out + err
    lines = err.rstrip("\n").splitlines()
    assert lines, err
    assert lines[-1] == "factpull: the tables are empty until the next successful build", err
    assert _rows(port, "select count(*) from public.zones") == [(0,)]

    # Drop the view and build again
    _execute(port, "drop view public.v")
    code, out, err = _run_build(capsys, build_args, repo_root)
    assert code == 0, out + err
    assert _rows(port, "select zone_id, label from public.zones order by zone_id") == [(5, "abc"), (6, "def")]
    assert _rows(port, "select x from public.mine") == [(7,)]