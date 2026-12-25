# hotdocs-criterion: sha256:e8975d9a7802ecd661cbf7533138d7ec42e951e99481d3375c552d5e96530c1a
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


def _rows(port, sql):
    import psycopg

    conn = psycopg.connect(host="127.0.0.1", port=port, user="factpull", dbname="postgres", autocommit=True)
    try:
        with conn.cursor() as cur:
            cur.execute(sql)
            if cur.description is None:
                return None
            return [tuple(r) for r in cur.fetchall()]
    finally:
        conn.close()


def _run_build(argv_tail, ws, capsys):
    capsys.readouterr()
    rc = build_task.main(["build", "--workspace", ws] + argv_tail, repo_root=_tool_root())
    out = capsys.readouterr()
    return rc, out.out, out.err


def test_cs_model_005_postgres_emptying_and_rebuild(tmp_path, monkeypatch, capsys):
    dmt = os.path.join(os.path.dirname(sys.executable), "dmt")
    if not os.path.isfile(dmt):
        pytest.fail("the real dmt command is missing: " + dmt)
    monkeypatch.setenv("FACTPULL_DMT", dmt)

    initdb = _find_pg_tool("initdb")
    pg_ctl = _find_pg_tool("pg_ctl")
    if not initdb or not pg_ctl:
        pytest.fail("initdb and pg_ctl not found (shutil.which or /usr/lib/postgresql/*/bin/)")

    import psycopg  # noqa: F401  (real psycopg is required; failing import fails the test)

    pg_env = dict(os.environ)
    pg_env["LC_ALL"] = "C"

    data_dir = tempfile.mkdtemp(dir="/tmp")
    started = False
    try:
        r = subprocess.run(
            [initdb, "-D", data_dir, "-U", "factpull", "-A", "trust", "-E", "UTF8", "--no-sync"],
            env=pg_env, capture_output=True, text=True,
        )
        assert r.returncode == 0, "initdb failed:\n" + r.stdout + r.stderr

        port = _free_port()
        r = subprocess.run(
            [pg_ctl, "-w", "-D", data_dir, "-l", os.path.join(data_dir, "server.log"),
             "-o", "-h 127.0.0.1 -p " + str(port) + " -k " + data_dir + " -F", "start"],
            env=pg_env, capture_output=True, text=True,
        )
        started = True
        assert r.returncode == 0, "pg_ctl start failed:\n" + r.stdout + r.stderr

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
            "duckdb_path = " + json.dumps(str(tmp_path / "factpull.duckdb")) + "\n"
            "postgres_url = " + json.dumps(url) + "\n"
        )
        (ws / "factpull.toml").write_text(toml, encoding="utf-8")
        (sources / "accounts.csv").write_text("account_id,zone_id\n1,5\n2,6\n", encoding="utf-8")
        (sources / "zones.csv").write_text("zone_id,label\n5,abc\n6,def\n", encoding="utf-8")
        monkeypatch.chdir(ws)
        wsp = str(ws)

        # First build, then the test's own table, then a forced build.
        rc, out, err = _run_build([], wsp, capsys)
        assert rc == 0, "first build failed:\nstdout:\n" + out + "\nstderr:\n" + err
        assert "Emptied" not in out

        _rows(port, "create table public.mine (x integer)")
        _rows(port, "insert into public.mine values (7)")

        rc, out, err = _run_build(["--force"], wsp, capsys)
        assert rc == 0, "forced build failed:\nstdout:\n" + out + "\nstderr:\n" + err
        assert "Emptied" not in out

        assert _rows(port, "select count(*) from public.accounts") == [(2,)]
        assert _rows(port, "select zone_id, label from public.zones order by zone_id") == [(5, "abc"), (6, "def")]
        assert _rows(port, "select count(*) from public.factpull_provenance") == [(8,)]

        # Label becomes numeric: the tables are emptied to apply the new model.
        (sources / "zones.csv").write_text("zone_id,label\n5,10\n6,20\n", encoding="utf-8")
        rc, out, err = _run_build([], wsp, capsys)
        assert rc == 0, "build after rewrite failed:\nstdout:\n" + out + "\nstderr:\n" + err
        emptied = [line for line in out.splitlines() if line.startswith("Emptied 2 table(s) ")]
        assert emptied, "no 'Emptied 2 table(s) ' line in stdout:\n" + out
        assert any("accounts" in line and "zones" in line for line in emptied), emptied
        assert _rows(port, "select zone_id, label from public.zones order by zone_id") == [(5, 10), (6, 20)]
        assert _rows(port, "select count(*) from public.accounts") == [(2,)]
        assert _rows(port, "select x from public.mine") == [(7,)]

        # A view blocks the type change: the build fails after emptying.
        _rows(port, "create view public.v as select label from public.zones")
        (sources / "zones.csv").write_text("zone_id,label\n5,abc\n6,def\n", encoding="utf-8")
        rc, out, err = _run_build([], wsp, capsys)
        assert rc == 1, "expected exit 1, got " + repr(rc) + "\nstdout:\n" + out + "\nstderr:\n" + err
        err_lines = err.rstrip("\n").splitlines()
        assert err_lines, "stderr is empty"
        assert err_lines[-1] == "factpull: the tables are empty until the next successful build", err
        assert _rows(port, "select count(*) from public.zones") == [(0,)]

        # Without the view, the next build succeeds.
        _rows(port, "drop view public.v")
        rc, out, err = _run_build([], wsp, capsys)
        assert rc == 0, "build after dropping the view failed:\nstdout:\n" + out + "\nstderr:\n" + err
        assert _rows(port, "select zone_id, label from public.zones order by zone_id") == [(5, "abc"), (6, "def")]
        assert _rows(port, "select x from public.mine") == [(7,)]
    finally:
        if started:
            subprocess.run(
                [pg_ctl, "-D", data_dir, "-m", "immediate", "stop"],
                env=pg_env, capture_output=True, text=True,
            )
        shutil.rmtree(data_dir, ignore_errors=True)