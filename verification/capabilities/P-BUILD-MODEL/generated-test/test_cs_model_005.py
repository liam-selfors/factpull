# hotdocs-criterion: sha256:b56738bfc894b9c0819d5803e0418ba02bfd046bc90dee4c0482c7057ab92747
import glob
import os
import shutil
import socket
import subprocess
import sys
import tempfile

import pytest

import build_task


def _find_pg_tools():
    initdb = shutil.which("initdb")
    pg_ctl = shutil.which("pg_ctl")
    if initdb and pg_ctl:
        return initdb, pg_ctl
    initdbs = sorted(glob.glob("/usr/lib/postgresql/*/bin/initdb"))
    pg_ctls = sorted(glob.glob("/usr/lib/postgresql/*/bin/pg_ctl"))
    if initdbs and pg_ctls:
        return initdbs[-1], pg_ctls[-1]
    return None, None


def _free_port():
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    return port


def _write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(text.encode("utf-8"))


def test_cs_model_005_postgres_rebuilds_empty_and_refill(tmp_path, monkeypatch, capsys):
    dmt = os.path.join(os.path.dirname(sys.executable), "dmt")
    if not os.path.isfile(dmt):
        pytest.fail("the real dmt command is missing: " + dmt)
    monkeypatch.setenv("FACTPULL_DMT", dmt)

    initdb, pg_ctl = _find_pg_tools()
    if not initdb or not pg_ctl:
        pytest.fail("initdb and pg_ctl were not found on PATH or under /usr/lib/postgresql/*/bin/")

    import psycopg  # a real psycopg; an ImportError fails the test

    pg_env = dict(os.environ)
    pg_env["LC_ALL"] = "C"

    data_dir = tempfile.mkdtemp(dir="/tmp")
    port = _free_port()
    log_path = os.path.join(data_dir, "server.log")
    try:
        r = subprocess.run(
            [initdb, "-D", data_dir, "-U", "factpull", "-A", "trust", "-E", "UTF8", "--no-sync"],
            env=pg_env, capture_output=True, text=True,
        )
        assert r.returncode == 0, "initdb failed:\n" + r.stdout + r.stderr
        r = subprocess.run(
            [pg_ctl, "-D", data_dir, "-w", "-l", log_path,
             "-o", "-h 127.0.0.1 -p " + str(port) + " -k " + data_dir + " -F", "start"],
            env=pg_env, capture_output=True, text=True,
        )
        if r.returncode != 0:
            log = ""
            if os.path.exists(log_path):
                with open(log_path, encoding="utf-8", errors="replace") as f:
                    log = f.read()
            pytest.fail("pg_ctl start failed:\n" + r.stdout + r.stderr + "\n" + log)

        conninfo = "host=127.0.0.1 port=" + str(port) + " user=factpull dbname=postgres"

        def sql(statement):
            with psycopg.connect(conninfo, autocommit=True) as conn:
                with conn.cursor() as cur:
                    cur.execute(statement)
                    if cur.description is not None:
                        return [tuple(row) for row in cur.fetchall()]
                    return None

        ws = tmp_path / "ws"
        ws.mkdir()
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
        _write(ws / "factpull.toml", toml)
        _write(ws / "sources" / "accounts.csv", "account_id,zone_id\n1,5\n2,6\n")
        _write(ws / "sources" / "zones.csv", "zone_id,label\n5,abc\n6,def\n")

        repo_root = str(tmp_path / "repo")
        os.makedirs(repo_root, exist_ok=True)

        def build(*extra):
            capsys.readouterr()
            code = build_task.main(["build", "--workspace", str(ws), *extra], repo_root=repo_root)
            out, err = capsys.readouterr()
            return code, out, err

        # First build, then an own table, then a forced build.
        code, out, err = build()
        assert code == 0, "first build failed:\n" + out + "\n" + err
        assert "Emptied" not in out, out

        sql("create table public.mine (x integer)")
        sql("insert into public.mine values (7)")

        code, out, err = build("--force")
        assert code == 0, "forced build failed:\n" + out + "\n" + err
        assert "Emptied" not in out, out

        assert sql("select count(*) from public.accounts") == [(2,)]
        assert sql("select zone_id, label from public.zones order by zone_id") == [(5, "abc"), (6, "def")]
        assert sql("select count(*) from public.factpull_provenance") == [(8,)]

        # A type change empties the tables and refills them.
        _write(ws / "sources" / "zones.csv", "zone_id,label\n5,10\n6,20\n")
        code, out, err = build()
        assert code == 0, "build after type change failed:\n" + out + "\n" + err
        emptied = [line for line in out.splitlines() if line.startswith("Emptied 2 table(s) ")]
        assert emptied, out
        assert any("accounts" in line and "zones" in line for line in emptied), out
        assert sql("select zone_id, label from public.zones order by zone_id") == [(5, 10), (6, 20)]
        assert sql("select count(*) from public.accounts") == [(2,)]
        assert sql("select x from public.mine") == [(7,)]

        # A view blocks the change: the tables are emptied and the build fails.
        sql("create view public.v as select label from public.zones")
        _write(ws / "sources" / "zones.csv", "zone_id,label\n5,abc\n6,def\n")
        code, out, err = build()
        assert code == 1, "build with blocking view: exit " + str(code) + "\n" + out + "\n" + err
        lines = err.rstrip("\n").splitlines()
        assert lines, err
        assert lines[-1] == "factpull: the tables are empty until the next successful build", err
        assert sql("select count(*) from public.zones") == [(0,)]

        # With the view gone, the next build succeeds.
        sql("drop view public.v")
        code, out, err = build()
        assert code == 0, "build after dropping view failed:\n" + out + "\n" + err
        assert sql("select zone_id, label from public.zones order by zone_id") == [(5, "abc"), (6, "def")]
        assert sql("select x from public.mine") == [(7,)]
    finally:
        subprocess.run(
            [pg_ctl, "-D", data_dir, "-m", "immediate", "stop"],
            env=pg_env, capture_output=True, text=True,
        )
        shutil.rmtree(data_dir, ignore_errors=True)