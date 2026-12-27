# hotdocs-criterion: sha256:3cd3d5579baa0cb6a42c4c43066420ff6d2d89b7ebf625b2f4a7a0f2b629bc9b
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


def _find_pg_bin(name):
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
    initdb = _find_pg_bin("initdb")
    pg_ctl = _find_pg_bin("pg_ctl")
    if not initdb or not pg_ctl:
        pytest.fail("initdb and pg_ctl not found (shutil.which or /usr/lib/postgresql/*/bin/)")
    base = tempfile.mkdtemp(dir="/tmp")
    env = dict(os.environ)
    env["LC_ALL"] = "C"
    started = False
    try:
        r = subprocess.run(
            [initdb, "-D", base, "-U", "factpull", "-A", "trust", "-E", "UTF8", "--no-sync"],
            env=env, capture_output=True, text=True,
        )
        if r.returncode != 0:
            pytest.fail("initdb failed: " + r.stdout + r.stderr)
        port = _free_port()
        opts = "-h 127.0.0.1 -p " + str(port) + " -k " + base + " -F"
        log = os.path.join(base, "server.log")
        r = subprocess.run(
            [pg_ctl, "-D", base, "-l", log, "-w", "-o", opts, "start"],
            env=env, capture_output=True, text=True,
        )
        started = True
        if r.returncode != 0:
            text = ""
            if os.path.exists(log):
                with open(log, encoding="utf-8", errors="replace") as f:
                    text = f.read()
            pytest.fail("pg_ctl start failed: " + r.stdout + r.stderr + text)
        yield port
    finally:
        if started:
            subprocess.run(
                [pg_ctl, "-D", base, "-m", "immediate", "stop"],
                env=env, capture_output=True, text=True,
            )
        shutil.rmtree(base, ignore_errors=True)


def test_cs_model_005_postgres_rebuilds(pg_server, tmp_path, monkeypatch, capfd):
    import psycopg

    port = pg_server

    dmt = os.path.join(os.path.dirname(sys.executable), "dmt")
    if not os.path.isfile(dmt):
        pytest.fail("real dmt not found at " + dmt)
    monkeypatch.setenv("FACTPULL_DMT", dmt)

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
        "postgres_url = " + '"' + url + '"' + "\n"
        "duckdb_path = " + '"' + str(tmp_path / "factpull.duckdb") + '"' + "\n"
    )
    (ws / "factpull.toml").write_text(toml, encoding="utf-8")
    (sources / "accounts.csv").write_text("account_id,zone_id\n1,5\n2,6\n", encoding="utf-8")
    (sources / "zones.csv").write_text("zone_id,label\n5,abc\n6,def\n", encoding="utf-8")

    root = _tool_root()
    capfd.readouterr()

    def build(*extra):
        code = build_task.main(["build", "--workspace", str(ws), *extra], repo_root=root)
        captured = capfd.readouterr()
        return code, captured.out, captured.err

    conninfo = "host=127.0.0.1 port=" + str(port) + " user=factpull dbname=postgres"

    def query(sql):
        with psycopg.connect(conninfo, autocommit=True) as conn:
            with conn.cursor() as cur:
                cur.execute(sql)
                if cur.description is None:
                    return None
                return [tuple(r) for r in cur.fetchall()]

    def zones():
        return query("select zone_id, label from public.zones order by zone_id")

    def account_count():
        return query("select count(*) from public.accounts")[0][0]

    # First build, then the user's own table, then a forced build
    code, out, err = build()
    assert code == 0, out + err
    assert "Emptied" not in out

    query("create table public.mine (x integer)")
    query("insert into public.mine values (7)")

    code, out, err = build("--force")
    assert code == 0, out + err
    assert "Emptied" not in out
    assert account_count() == 2
    assert zones() == [(5, "abc"), (6, "def")]
    assert query("select count(*) from public.factpull_provenance")[0][0] == 8

    # Label type changes: tables are emptied and rebuilt
    (sources / "zones.csv").write_text("zone_id,label\n5,10\n6,20\n", encoding="utf-8")
    code, out, err = build()
    assert code == 0, out + err
    emptied = [line for line in out.splitlines() if line.startswith("Emptied 2 table(s) ")]
    assert emptied, out
    assert any("accounts" in line and "zones" in line for line in emptied), out
    assert zones() == [(5, 10), (6, 20)]
    assert account_count() == 2
    assert query("select x from public.mine") == [(7,)]

    # A view blocks the type change: build fails with tables emptied
    query("create view public.v as select label from public.zones")
    (sources / "zones.csv").write_text("zone_id,label\n5,abc\n6,def\n", encoding="utf-8")
    code, out, err = build()
    assert code == 1, out + err
    err_lines = err.rstrip("\n").splitlines()
    assert err_lines, err
    assert err_lines[-1] == "factpull: the tables are empty until the next successful build"
    assert zones() == []

    # Dropping the view lets the next build succeed
    query("drop view public.v")
    code, out, err = build()
    assert code == 0, out + err
    assert zones() == [(5, "abc"), (6, "def")]
    assert query("select x from public.mine") == [(7,)]