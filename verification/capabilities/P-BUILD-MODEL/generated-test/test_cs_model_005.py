# hotdocs-criterion: sha256:4d14b10c974225ab850a98a42e968f7cc5074405dd521a3e033ac91ea7948fb9
"""CS-MODEL-005: factpull build against a real PostgreSQL server, with the real dmt."""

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


LAST_LINE = "factpull: the tables are empty until the next successful build"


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
    try:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]
    finally:
        s.close()


@pytest.fixture
def pg_server():
    initdb = _find_pg_tool("initdb")
    pg_ctl = _find_pg_tool("pg_ctl")
    if initdb is None or pg_ctl is None:
        pytest.fail("initdb and pg_ctl not found with shutil.which or in /usr/lib/postgresql/*/bin/")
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
        log_path = os.path.join(data_dir, "server.log")
        opts = "-h 127.0.0.1 -p " + str(port) + " -k " + data_dir + " -F"
        started = True
        r = subprocess.run(
            [pg_ctl, "-D", data_dir, "-w", "-l", log_path, "-o", opts, "start"],
            env=env, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            timeout=300,
        )
        if r.returncode != 0:
            log = ""
            try:
                with open(log_path, encoding="utf-8", errors="replace") as f:
                    log = f.read()
            except OSError:
                pass
            pytest.fail("pg_ctl start failed (exit " + str(r.returncode) + "): " + log)
        yield port
    finally:
        if started:
            try:
                subprocess.run(
                    [pg_ctl, "-D", data_dir, "-m", "immediate", "stop"],
                    env=env, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL, timeout=120,
                )
            except Exception:
                pass
        shutil.rmtree(data_dir, ignore_errors=True)


def _sql(url, statement, fetch=True):
    import psycopg

    with psycopg.connect(url, autocommit=True) as conn:
        with conn.cursor() as cur:
            cur.execute(statement)
            if fetch:
                return [tuple(row) for row in cur.fetchall()]
            return None


def _run_build(capsys, workspace, repo_root, *extra):
    capsys.readouterr()
    code = build_task.main(["build", "--workspace", workspace, *extra], repo_root=repo_root)
    out, err = capsys.readouterr()
    return code, out, err


def _write(path, text):
    with open(path, "w", encoding="utf-8", newline="") as f:
        f.write(text)


def test_cs_model_005_postgres_rebuilds_and_empties(pg_server, tmp_path, monkeypatch, capsys):
    dmt = os.path.join(os.path.dirname(sys.executable), "dmt")
    if not os.path.isfile(dmt):
        pytest.fail("real dmt not found at " + dmt)
    monkeypatch.setenv("FACTPULL_DMT", dmt)

    port = pg_server
    url = "postgresql://factpull@127.0.0.1:" + str(port) + "/postgres"
    repo_root = _tool_root()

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
        "postgres_url = " + json.dumps(url) + "\n"
        "duckdb_path = " + json.dumps(str(tmp_path / "factpull.duckdb")) + "\n"
    )
    _write(ws / "factpull.toml", toml)
    _write(sources / "accounts.csv", "account_id,zone_id\n1,5\n2,6\n")
    _write(sources / "zones.csv", "zone_id,label\n5,abc\n6,def\n")
    monkeypatch.chdir(str(ws))
    workspace = str(ws)

    # First build, then the test's own table, then a forced build.
    code, out, err = _run_build(capsys, workspace, repo_root)
    assert code == 0, "first build failed:\n" + out + "\n" + err
    assert "Emptied" not in out

    _sql(url, "create table public.mine (x integer)", fetch=False)
    _sql(url, "insert into public.mine values (7)", fetch=False)

    code, out, err = _run_build(capsys, workspace, repo_root, "--force")
    assert code == 0, "forced build failed:\n" + out + "\n" + err
    assert "Emptied" not in out

    assert _sql(url, "select count(*) from public.accounts") == [(2,)]
    assert _sql(url, "select zone_id, label from public.zones order by zone_id") == [(5, "abc"), (6, "def")]
    assert _sql(url, "select count(*) from public.factpull_provenance") == [(8,)]

    # A type change that needs room: labels become numbers.
    _write(sources / "zones.csv", "zone_id,label\n5,10\n6,20\n")
    code, out, err = _run_build(capsys, workspace, repo_root)
    assert code == 0, "build after label change failed:\n" + out + "\n" + err
    emptied = [line for line in out.splitlines() if line.startswith("Emptied 2 table(s) ")]
    assert emptied, "no 'Emptied 2 table(s) ' line in stdout:\n" + out
    assert any("accounts" in line and "zones" in line for line in emptied), emptied
    assert _sql(url, "select zone_id, label from public.zones order by zone_id") == [(5, 10), (6, 20)]
    assert _sql(url, "select count(*) from public.accounts") == [(2,)]
    assert _sql(url, "select x from public.mine") == [(7,)]

    # A view on zones blocks the change back: the build fails with the tables emptied.
    _sql(url, "create view public.v as select label from public.zones", fetch=False)
    _write(sources / "zones.csv", "zone_id,label\n5,abc\n6,def\n")
    code, out, err = _run_build(capsys, workspace, repo_root)
    assert code == 1, "expected exit 1, got " + repr(code) + ":\n" + out + "\n" + err
    err_lines = [line for line in err.splitlines() if line.strip() != ""]
    assert err_lines, "stderr is empty"
    assert err_lines[-1] == LAST_LINE, err
    assert _sql(url, "select count(*) from public.zones") == [(0,)]

    # Without the view the next build succeeds.
    _sql(url, "drop view public.v", fetch=False)
    code, out, err = _run_build(capsys, workspace, repo_root)
    assert code == 0, "build after dropping the view failed:\n" + out + "\n" + err
    assert _sql(url, "select zone_id, label from public.zones order by zone_id") == [(5, "abc"), (6, "def")]
    assert _sql(url, "select x from public.mine") == [(7,)]