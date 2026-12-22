# hotdocs-criterion: sha256:641155f62a92ca588580f828619e695efa817776f2cb5d1672f9c30d4daa8ce8
import contextlib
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
    matches = [m for m in matches if os.path.isfile(m) and os.access(m, os.X_OK)]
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


@contextlib.contextmanager
def _postgres(initdb, pg_ctl):
    data_dir = tempfile.mkdtemp(dir="/tmp")
    env = dict(os.environ)
    env["LC_ALL"] = "C"
    started = False
    try:
        r = subprocess.run(
            [initdb, "-D", data_dir, "-U", "factpull", "-A", "trust", "-E", "UTF8", "--no-sync"],
            env=env, capture_output=True, text=True, timeout=600,
        )
        assert r.returncode == 0, "initdb failed:\n" + r.stdout + "\n" + r.stderr
        port = _free_port()
        log_path = os.path.join(data_dir, "server.log")
        started = True
        r = subprocess.run(
            [pg_ctl, "-D", data_dir, "-w", "-l", log_path,
             "-o", "-h 127.0.0.1 -p " + str(port) + " -k " + data_dir + " -F", "start"],
            env=env, capture_output=True, text=True, timeout=600,
        )
        if r.returncode != 0:
            log = ""
            try:
                with open(log_path, encoding="utf-8", errors="replace") as f:
                    log = f.read()
            except OSError:
                pass
            raise AssertionError("pg_ctl start failed:\n" + r.stdout + "\n" + r.stderr + "\n" + log)
        yield port
    finally:
        if started:
            try:
                subprocess.run(
                    [pg_ctl, "-D", data_dir, "-m", "immediate", "stop"],
                    env=env, capture_output=True, text=True, timeout=300,
                )
            except Exception:
                pass
        shutil.rmtree(data_dir, ignore_errors=True)


def _write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="") as f:
        f.write(text)


def _sql(port, statement, fetch=True):
    import psycopg

    conninfo = "host=127.0.0.1 port=" + str(port) + " user=factpull dbname=postgres"
    with psycopg.connect(conninfo, autocommit=True) as conn:
        with conn.cursor() as cur:
            cur.execute(statement)
            if fetch:
                return cur.fetchall()
            return None


def _build(capsys, workspace, *extra):
    capsys.readouterr()
    rc = build_task.main(["build", "--workspace", workspace] + list(extra), repo_root=_tool_root())
    rc = 0 if rc is None else int(rc)
    captured = capsys.readouterr()
    return rc, captured.out, captured.err


def _last_line(text):
    lines = [l for l in text.splitlines() if l.strip()]
    return lines[-1] if lines else ""


def test_cs_model_005_postgres_rebuild_empties_and_reloads(tmp_path, monkeypatch, capsys):
    dmt = os.path.join(os.path.dirname(sys.executable), "dmt")
    if not os.path.isfile(dmt):
        pytest.fail("the real dmt command is missing at " + dmt)
    monkeypatch.setenv("FACTPULL_DMT", dmt)

    initdb = _find_pg_tool("initdb")
    pg_ctl = _find_pg_tool("pg_ctl")
    if initdb is None or pg_ctl is None:
        pytest.fail("initdb and pg_ctl not found on PATH or under /usr/lib/postgresql/*/bin/")

    import psycopg  # noqa: F401  (real psycopg, never faked)

    with _postgres(initdb, pg_ctl) as port:
        workspace = str(tmp_path / "ws")
        os.makedirs(workspace)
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
            "postgres_url = " + repr(url) + "\n"
            "duckdb_path = " + repr(str(tmp_path / "factpull.duckdb")) + "\n"
        )
        _write(os.path.join(workspace, "factpull.toml"), toml)
        accounts = os.path.join(workspace, "sources", "accounts.csv")
        zones = os.path.join(workspace, "sources", "zones.csv")
        _write(accounts, "account_id,zone_id\n1,5\n2,6\n")
        _write(zones, "zone_id,label\n5,abc\n6,def\n")

        # First build, then a table of the user's own, then a forced build.
        rc, out, err = _build(capsys, workspace)
        assert rc == 0, out + "\n" + err
        assert "Emptied" not in out

        _sql(port, "create table public.mine (x integer)", fetch=False)
        _sql(port, "insert into public.mine values (7)", fetch=False)

        rc, out, err = _build(capsys, workspace, "--force")
        assert rc == 0, out + "\n" + err
        assert "Emptied" not in out

        assert _sql(port, "select count(*) from public.accounts")[0][0] == 2
        assert _sql(port, "select zone_id, label from public.zones order by zone_id") == [(5, "abc"), (6, "def")]
        assert _sql(port, "select count(*) from public.factpull_provenance")[0][0] == 8

        # The label column turns into numbers: the build makes room.
        _write(zones, "zone_id,label\n5,10\n6,20\n")
        rc, out, err = _build(capsys, workspace)
        assert rc == 0, out + "\n" + err
        emptied = [l for l in out.splitlines() if l.startswith("Emptied 2 table(s) ")]
        assert len(emptied) == 1, out
        assert "accounts" in emptied[0]
        assert "zones" in emptied[0]
        assert _sql(port, "select zone_id, label from public.zones order by zone_id") == [(5, 10), (6, 20)]
        assert _sql(port, "select count(*) from public.accounts")[0][0] == 2
        assert _sql(port, "select x from public.mine") == [(7,)]

        # A view blocks the change back to text: apply fails after emptying.
        _sql(port, "create view public.v as select label from public.zones", fetch=False)
        _write(zones, "zone_id,label\n5,abc\n6,def\n")
        rc, out, err = _build(capsys, workspace)
        assert rc == 1, out + "\n" + err
        assert _last_line(err) == "factpull: the tables are empty until the next successful build", err
        assert _sql(port, "select count(*) from public.zones")[0][0] == 0

        # Without the view, the next build succeeds.
        _sql(port, "drop view public.v", fetch=False)
        rc, out, err = _build(capsys, workspace)
        assert rc == 0, out + "\n" + err
        assert _sql(port, "select zone_id, label from public.zones order by zone_id") == [(5, "abc"), (6, "def")]
        assert _sql(port, "select x from public.mine") == [(7,)]