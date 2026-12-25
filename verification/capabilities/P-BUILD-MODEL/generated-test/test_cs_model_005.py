# hotdocs-criterion: sha256:e975cd8590e2c36289a9d6c0bc12688e64d4a9a11b3819ea6fc39aac5f0935bd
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


def _tool_root():
    gen = next(p for p in Path(build_task.__file__).resolve().parents if p.name == "gen")
    return str(gen.parent)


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
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    return port


@pytest.fixture
def pg_server():
    initdb = _find_pg_tool("initdb")
    pg_ctl = _find_pg_tool("pg_ctl")
    if not initdb or not pg_ctl:
        pytest.fail("initdb and pg_ctl not found on PATH or under /usr/lib/postgresql/*/bin/")
    try:
        import psycopg  # noqa: F401
    except ImportError:
        pytest.fail("psycopg is not installed")

    env = dict(os.environ)
    env["LC_ALL"] = "C"
    data_dir = tempfile.mkdtemp(dir="/tmp")
    port = _free_port()
    started = False
    try:
        r = subprocess.run(
            [initdb, "-D", data_dir, "-U", "factpull", "-A", "trust", "-E", "UTF8", "--no-sync"],
            env=env, capture_output=True, text=True, timeout=300,
        )
        assert r.returncode == 0, "initdb failed:\n" + r.stdout + "\n" + r.stderr
        log_path = os.path.join(data_dir, "server.log")
        options = "-h 127.0.0.1 -p " + str(port) + " -k " + data_dir + " -F"
        started = True
        r = subprocess.run(
            [pg_ctl, "-D", data_dir, "-o", options, "-l", log_path, "-w", "start"],
            env=env, capture_output=True, text=True, timeout=300,
        )
        if r.returncode != 0:
            log = ""
            if os.path.exists(log_path):
                with open(log_path, encoding="utf-8", errors="replace") as f:
                    log = f.read()
            pytest.fail("pg_ctl start failed:\n" + r.stdout + "\n" + r.stderr + "\n" + log)
        yield port
    finally:
        if started:
            subprocess.run(
                [pg_ctl, "-D", data_dir, "-m", "immediate", "-w", "stop"],
                env=env, capture_output=True, text=True, timeout=300,
            )
        shutil.rmtree(data_dir, ignore_errors=True)


def _url(port):
    return "postgresql://factpull@127.0.0.1:" + str(port) + "/postgres"


def _query(port, sql):
    import psycopg
    with psycopg.connect(_url(port), autocommit=True) as conn:
        with conn.cursor() as cur:
            cur.execute(sql)
            if cur.description is None:
                return None
            return [tuple(row) for row in cur.fetchall()]


def _exec(port, sql):
    _query(port, sql)


def _run_build(capsys, workspace, *extra):
    capsys.readouterr()
    rc = build_task.main(["build", "--workspace", workspace] + list(extra), repo_root=_tool_root())
    out = capsys.readouterr()
    return rc, out.out, out.err


def test_cs_model_005_postgres_rebuild_empties_and_refills(tmp_path, monkeypatch, capsys, pg_server):
    dmt = os.path.join(os.path.dirname(sys.executable), "dmt")
    if not os.path.isfile(dmt):
        pytest.fail("real dmt not found at " + dmt)
    monkeypatch.setenv("FACTPULL_DMT", dmt)

    port = pg_server
    workspace = tmp_path / "ws"
    sources = workspace / "sources"
    sources.mkdir(parents=True)
    toml = (
        "[sources]\n"
        "paths = [\"sources\"]\n"
        "\n"
        "[model]\n"
        "provider = \"none\"\n"
        "\n"
        "[output]\n"
        "target = \"postgres\"\n"
        "postgres_url = " + '"' + _url(port) + '"' + "\n"
        "duckdb_path = \"factpull.duckdb\"\n"
    )
    (workspace / "factpull.toml").write_bytes(toml.encode("utf-8"))
    (sources / "accounts.csv").write_bytes(b"account_id,zone_id\n1,5\n2,6\n")
    (sources / "zones.csv").write_bytes(b"zone_id,label\n5,abc\n6,def\n")
    ws = str(workspace)

    # First build
    rc, out, err = _run_build(capsys, ws)
    assert rc == 0, "first build failed:\n" + out + "\n" + err
    assert "Emptied" not in out

    _exec(port, "create table public.mine (x integer)")
    _exec(port, "insert into public.mine values (7)")

    rc, out, err = _run_build(capsys, ws, "--force")
    assert rc == 0, "forced build failed:\n" + out + "\n" + err
    assert "Emptied" not in out

    assert _query(port, "select count(*) from public.accounts") == [(2,)]
    assert _query(port, "select zone_id, label from public.zones order by zone_id") == [(5, "abc"), (6, "def")]
    assert _query(port, "select count(*) from public.factpull_provenance") == [(8,)]

    # Label becomes numeric
    (sources / "zones.csv").write_bytes(b"zone_id,label\n5,10\n6,20\n")
    rc, out, err = _run_build(capsys, ws)
    assert rc == 0, "build after type change failed:\n" + out + "\n" + err
    emptied = [line for line in out.splitlines() if line.startswith("Emptied 2 table(s) ")]
    assert emptied, "no Emptied line in:\n" + out
    assert any("accounts" in line and "zones" in line for line in emptied), out
    assert _query(port, "select zone_id, label from public.zones order by zone_id") == [(5, 10), (6, 20)]
    assert _query(port, "select count(*) from public.accounts") == [(2,)]
    assert _query(port, "select x from public.mine") == [(7,)]

    # A view blocks the type change back
    _exec(port, "create view public.v as select label from public.zones")
    (sources / "zones.csv").write_bytes(b"zone_id,label\n5,abc\n6,def\n")
    rc, out, err = _run_build(capsys, ws)
    assert rc == 1, "expected exit 1:\n" + out + "\n" + err
    err_lines = [line for line in err.splitlines() if line.strip() != ""]
    assert err_lines, "no stderr"
    assert err_lines[-1] == "factpull: the tables are empty until the next successful build", err
    assert _query(port, "select count(*) from public.zones") == [(0,)]

    # Drop the view and build again
    _exec(port, "drop view public.v")
    rc, out, err = _run_build(capsys, ws)
    assert rc == 0, "build after dropping view failed:\n" + out + "\n" + err
    assert _query(port, "select zone_id, label from public.zones order by zone_id") == [(5, "abc"), (6, "def")]
    assert _query(port, "select x from public.mine") == [(7,)]