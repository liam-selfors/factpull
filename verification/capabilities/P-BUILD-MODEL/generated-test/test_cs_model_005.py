# hotdocs-criterion: sha256:4e748044d2c114551df846b539b8a4a50bc2a78187230cfb503d994cc2511003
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


def _repo_root():
    gen = next((p for p in Path(build_task.__file__).resolve().parents if p.name == "gen"), None)
    return str(gen.parent) if gen is not None else "."


def _find_pg_tools():
    initdb = shutil.which("initdb")
    pg_ctl = shutil.which("pg_ctl")
    if initdb and pg_ctl:
        return initdb, pg_ctl
    for bindir in sorted(glob.glob("/usr/lib/postgresql/*/bin/"), reverse=True):
        i = os.path.join(bindir, "initdb")
        c = os.path.join(bindir, "pg_ctl")
        if os.path.isfile(i) and os.path.isfile(c):
            return i, c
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


def test_cs_model_005_postgres_rebuild_empties_and_refills(tmp_path, monkeypatch, capfd):
    dmt = os.path.join(os.path.dirname(sys.executable), "dmt")
    if not os.path.isfile(dmt):
        pytest.fail("real dmt not found at " + dmt)
    monkeypatch.setenv("FACTPULL_DMT", dmt)

    try:
        import psycopg
    except ImportError as exc:  # pragma: no cover
        pytest.fail("psycopg is not installed: " + str(exc))

    initdb, pg_ctl = _find_pg_tools()
    if not initdb or not pg_ctl:
        pytest.fail("initdb and pg_ctl not found with shutil.which or in /usr/lib/postgresql/*/bin/")

    pg_env = dict(os.environ)
    pg_env["LC_ALL"] = "C"
    datadir = tempfile.mkdtemp(dir="/tmp")
    logfile = os.path.join(datadir, "server.log")
    port = _free_port()
    try:
        r = subprocess.run(
            [initdb, "-D", datadir, "-U", "factpull", "-A", "trust", "-E", "UTF8", "--no-sync"],
            env=pg_env, capture_output=True, text=True,
        )
        assert r.returncode == 0, "initdb failed: " + r.stdout + r.stderr
        opts = "-h 127.0.0.1 -p " + str(port) + " -k " + datadir + " -F"
        r = subprocess.run(
            [pg_ctl, "-D", datadir, "-w", "-l", logfile, "-o", opts, "start"],
            env=pg_env, capture_output=True, text=True,
        )
        if r.returncode != 0:
            log = ""
            if os.path.exists(logfile):
                with open(logfile, encoding="utf-8", errors="replace") as fh:
                    log = fh.read()
            pytest.fail("pg_ctl start failed: " + r.stdout + r.stderr + log)

        url = "postgresql://factpull@127.0.0.1:" + str(port) + "/postgres"

        ws = tmp_path / "ws"
        sources = ws / "sources"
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
            "duckdb_path = " + json.dumps(str(tmp_path / "factpull.duckdb")) + "\n"
            "postgres_url = " + json.dumps(url) + "\n"
        )
        _write(ws / "factpull.toml", toml)
        _write(sources / "accounts.csv", "account_id,zone_id\n1,5\n2,6\n")
        _write(sources / "zones.csv", "zone_id,label\n5,abc\n6,def\n")
        monkeypatch.chdir(ws)

        repo_root = _repo_root()

        def build(*extra):
            capfd.readouterr()
            code = build_task.main(["build", "--workspace", str(ws), *extra], repo_root=repo_root)
            out, err = capfd.readouterr()
            return code, out, err

        def query(sql):
            with psycopg.connect(url, autocommit=True) as conn:
                with conn.cursor() as cur:
                    cur.execute(sql)
                    if cur.description is None:
                        return None
                    return [tuple(row) for row in cur.fetchall()]

        def zones():
            return query("select zone_id, label from public.zones order by zone_id")

        def count(table):
            return query("select count(*) from " + table)[0][0]

        # First build, then a user table, then a forced build.
        code, out, err = build()
        assert code == 0, out + err
        assert "Emptied" not in out
        query("create table public.mine (x integer)")
        query("insert into public.mine values (7)")
        code, out, err = build("--force")
        assert code == 0, out + err
        assert "Emptied" not in out
        assert count("public.accounts") == 2
        assert zones() == [(5, "abc"), (6, "def")]
        assert count("public.factpull_provenance") == 8

        # Label becomes a number: tables are emptied and refilled.
        _write(sources / "zones.csv", "zone_id,label\n5,10\n6,20\n")
        code, out, err = build()
        assert code == 0, out + err
        emptied = [line for line in out.splitlines() if line.startswith("Emptied 2 table(s) ")]
        assert emptied, out
        assert any("accounts" in line and "zones" in line for line in emptied), out
        assert zones() == [(5, 10), (6, 20)]
        assert count("public.accounts") == 2
        assert query("select x from public.mine") == [(7,)]

        # A view on zones blocks the change after the tables were emptied.
        query("create view public.v as select label from public.zones")
        _write(sources / "zones.csv", "zone_id,label\n5,abc\n6,def\n")
        code, out, err = build()
        assert code == 1, out + err
        lines = [line for line in err.splitlines() if line.strip()]
        assert lines, err
        assert lines[-1] == "factpull: the tables are empty until the next successful build", err
        assert count("public.zones") == 0

        # Dropping the view lets the next build succeed.
        query("drop view public.v")
        code, out, err = build()
        assert code == 0, out + err
        assert zones() == [(5, "abc"), (6, "def")]
        assert query("select x from public.mine") == [(7,)]
    finally:
        subprocess.run(
            [pg_ctl, "-D", datadir, "-m", "immediate", "stop"],
            env=pg_env, capture_output=True, text=True,
        )
        shutil.rmtree(datadir, ignore_errors=True)