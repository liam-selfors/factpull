# hotdocs-criterion: sha256:951dd0b378d2f15de55b8fb35009889b8c1daf7f0456d3782883f7b83eaa0afb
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
    for p in Path(build_task.__file__).resolve().parents:
        if p.name == "gen":
            return str(p.parent)
    return "."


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
    i = sorted(glob.glob("/usr/lib/postgresql/*/bin/initdb"))
    c = sorted(glob.glob("/usr/lib/postgresql/*/bin/pg_ctl"))
    return (initdb or (i[-1] if i else None)), (pg_ctl or (c[-1] if c else None))


def _free_port():
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    return port


def _write(path, text):
    with open(path, "w", encoding="utf-8", newline="") as f:
        f.write(text)


def test_cs_model_005_postgres_rebuild_empties_and_refills(tmp_path, monkeypatch, capfd):
    dmt = os.path.join(os.path.dirname(sys.executable), "dmt")
    if not os.path.isfile(dmt):
        pytest.fail("real dmt not found at " + dmt)
    monkeypatch.setenv("FACTPULL_DMT", dmt)

    initdb, pg_ctl = _find_pg()
    if not initdb or not pg_ctl:
        pytest.fail("initdb and pg_ctl not found")

    import psycopg  # real psycopg, never faked

    env = dict(os.environ)
    env["LC_ALL"] = "C"
    data = tempfile.mkdtemp(dir="/tmp")
    started = False
    try:
        r = subprocess.run(
            [initdb, "-D", data, "-U", "factpull", "-A", "trust", "-E", "UTF8", "--no-sync"],
            env=env, capture_output=True, text=True, timeout=300,
        )
        assert r.returncode == 0, "initdb failed: " + r.stdout + r.stderr
        port = _free_port()
        log = os.path.join(data, "server.log")
        started = True
        r = subprocess.run(
            [pg_ctl, "-w", "-D", data, "-l", log, "-o",
             "-h 127.0.0.1 -p " + str(port) + " -k " + data + " -F", "start"],
            env=env, capture_output=True, text=True, timeout=300,
        )
        if r.returncode != 0:
            server_log = ""
            if os.path.exists(log):
                with open(log, encoding="utf-8", errors="replace") as f:
                    server_log = f.read()
            pytest.fail("pg_ctl start failed: " + r.stdout + r.stderr + server_log)

        def connect():
            return psycopg.connect(host="127.0.0.1", port=port, user="factpull",
                                   dbname="postgres", autocommit=True)

        def rows(sql):
            with connect() as conn:
                with conn.cursor() as cur:
                    cur.execute(sql)
                    return [tuple(x) for x in cur.fetchall()]

        def execute(sql):
            with connect() as conn:
                with conn.cursor() as cur:
                    cur.execute(sql)

        ws = tmp_path / "ws"
        (ws / "sources").mkdir(parents=True)
        url = "postgresql://factpull@127.0.0.1:" + str(port) + "/postgres"
        _write(str(ws / "factpull.toml"),
               "[sources]\n"
               "paths = [\"sources\"]\n\n"
               "[model]\n"
               "provider = \"none\"\n\n"
               "[output]\n"
               "target = \"postgres\"\n"
               "postgres_url = " + '"' + url + '"' + "\n")
        accounts = str(ws / "sources" / "accounts.csv")
        zones = str(ws / "sources" / "zones.csv")
        _write(accounts, "account_id,zone_id\n1,5\n2,6\n")
        _write(zones, "zone_id,label\n5,abc\n6,def\n")

        repo_root = _tool_root()

        def build(*extra):
            capfd.readouterr()
            code = build_task.main(["build", "--workspace", str(ws), *extra], repo_root=repo_root)
            out, err = capfd.readouterr()
            return code, out, err

        # First build, own table, forced build
        code, out, err = build()
        assert code == 0, out + err
        assert "Emptied" not in out
        execute("create table public.mine (x integer)")
        execute("insert into public.mine values (7)")
        code, out, err = build("--force")
        assert code == 0, out + err
        assert "Emptied" not in out
        assert rows("select count(*) from public.accounts") == [(2,)]
        assert rows("select zone_id, label from public.zones order by zone_id") == [(5, "abc"), (6, "def")]
        assert rows("select count(*) from public.factpull_provenance") == [(8,)]

        # Label becomes a number: tables emptied and refilled
        _write(zones, "zone_id,label\n5,10\n6,20\n")
        code, out, err = build()
        assert code == 0, out + err
        emptied = [ln for ln in out.splitlines() if ln.startswith("Emptied 2 table(s) ")]
        assert emptied, out
        assert "accounts" in emptied[0] and "zones" in emptied[0], emptied[0]
        assert rows("select zone_id, label from public.zones order by zone_id") == [(5, 10), (6, 20)]
        assert rows("select count(*) from public.accounts") == [(2,)]
        assert rows("select x from public.mine") == [(7,)]

        # A view blocks the change: build fails with tables left empty
        execute("create view public.v as select label from public.zones")
        _write(zones, "zone_id,label\n5,abc\n6,def\n")
        code, out, err = build()
        assert code == 1, out + err
        err_lines = [ln for ln in err.splitlines() if ln.strip() != ""]
        assert err_lines, err
        assert err_lines[-1] == "factpull: the tables are empty until the next successful build", err
        assert rows("select count(*) from public.zones") == [(0,)]

        # Drop the view: build succeeds again
        execute("drop view public.v")
        code, out, err = build()
        assert code == 0, out + err
        assert rows("select zone_id, label from public.zones order by zone_id") == [(5, "abc"), (6, "def")]
        assert rows("select x from public.mine") == [(7,)]
    finally:
        if started:
            subprocess.run([pg_ctl, "-D", data, "-m", "immediate", "stop"],
                           env=env, capture_output=True, text=True, timeout=120)
        shutil.rmtree(data, ignore_errors=True)