# hotdocs-criterion: sha256:b8d64484702acbf0e6b9f312f6649f8734cc1aa90824ced84ba6024f155e86f8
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


def _repo_root():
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
    base = tempfile.mkdtemp(dir="/tmp")
    data = os.path.join(base, "data")
    logfile = os.path.join(base, "server.log")
    env = dict(os.environ)
    env["LC_ALL"] = "C"
    port = _free_port()
    started = False
    try:
        subprocess.run(
            [initdb, "-D", data, "-U", "factpull", "-A", "trust", "-E", "UTF8", "--no-sync"],
            env=env, check=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
        )
        opts = "-h 127.0.0.1 -p " + str(port) + " -k " + base + " -F"
        res = subprocess.run(
            [pg_ctl, "-w", "-D", data, "-l", logfile, "-o", opts, "start"],
            env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
        )
        started = True
        if res.returncode != 0:
            log = ""
            if os.path.exists(logfile):
                with open(logfile, encoding="utf-8", errors="replace") as fh:
                    log = fh.read()
            pytest.fail("pg_ctl start failed: " + res.stderr.decode(errors="replace") + "\n" + log)
        yield port
    finally:
        if started:
            subprocess.run(
                [pg_ctl, "-D", data, "-m", "immediate", "stop"],
                env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            )
        shutil.rmtree(base, ignore_errors=True)


def _connect(port):
    import psycopg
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
    with open(path, "w", encoding="utf-8", newline="") as fh:
        fh.write(text)


def test_cs_model_005_postgres_rebuilds_keep_own_tables(tmp_path, monkeypatch, capsys, pg_server):
    dmt = os.path.join(os.path.dirname(sys.executable), "dmt")
    if not os.path.isfile(dmt):
        pytest.fail("real dmt not found at " + dmt)
    monkeypatch.setenv("FACTPULL_DMT", dmt)

    port = pg_server
    ws = tmp_path / "ws"
    sources = ws / "sources"
    sources.mkdir(parents=True)
    url = "postgresql://factpull@127.0.0.1:" + str(port) + "/postgres"
    toml = (
        "[sources]\n"
        "paths = [" + repr("sources") + "]\n"
        "\n"
        "[model]\n"
        "provider = " + repr("none") + "\n"
        "\n"
        "[output]\n"
        "target = " + repr("postgres") + "\n"
        "duckdb_path = " + repr(str(tmp_path / "factpull.duckdb")) + "\n"
        "postgres_url = " + repr(url) + "\n"
    )
    _write(str(ws / "factpull.toml"), toml)
    _write(str(sources / "accounts.csv"), "account_id,zone_id\n1,5\n2,6\n")
    _write(str(sources / "zones.csv"), "zone_id,label\n5,abc\n6,def\n")

    repo_root = _repo_root()

    def build(*extra):
        code = build_task.main(["build", "--workspace", str(ws)] + list(extra), repo_root=repo_root)
        out = capsys.readouterr()
        return code, out.out, out.err

    zones_sql = "select zone_id, label from public.zones order by zone_id"

    # First build, own table, forced build
    code, out, err = build()
    assert code == 0, out + "\n" + err
    assert "Emptied" not in out

    _execute(port, "create table public.mine (x integer)")
    _execute(port, "insert into public.mine values (7)")

    code, out, err = build("--force")
    assert code == 0, out + "\n" + err
    assert "Emptied" not in out

    assert _rows(port, "select count(*) from public.accounts")[0][0] == 2
    assert _rows(port, zones_sql) == [(5, "abc"), (6, "def")]
    assert _rows(port, "select count(*) from public.factpull_provenance")[0][0] == 8

    # Type change: labels become numbers
    _write(str(sources / "zones.csv"), "zone_id,label\n5,10\n6,20\n")
    code, out, err = build()
    assert code == 0, out + "\n" + err
    emptied = [line for line in out.splitlines() if line.startswith("Emptied 2 table(s) ")]
    assert emptied, out
    assert any("accounts" in line and "zones" in line for line in emptied), emptied
    assert _rows(port, zones_sql) == [(5, 10), (6, 20)]
    assert _rows(port, "select count(*) from public.accounts")[0][0] == 2
    assert _rows(port, "select x from public.mine") == [(7,)]

    # A view blocks the change back
    _execute(port, "create view public.v as select label from public.zones")
    _write(str(sources / "zones.csv"), "zone_id,label\n5,abc\n6,def\n")
    code, out, err = build()
    assert code == 1, out + "\n" + err
    err_lines = [line for line in err.splitlines() if line.strip() != ""]
    assert err_lines, err
    assert err_lines[-1] == "factpull: the tables are empty until the next successful build", err
    assert _rows(port, "select count(*) from public.zones")[0][0] == 0

    # Drop the view and build again
    _execute(port, "drop view public.v")
    code, out, err = build()
    assert code == 0, out + "\n" + err
    assert _rows(port, zones_sql) == [(5, "abc"), (6, "def")]
    assert _rows(port, "select x from public.mine") == [(7,)]