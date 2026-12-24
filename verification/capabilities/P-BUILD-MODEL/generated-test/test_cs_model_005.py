# hotdocs-criterion: sha256:f78f72d10b141c3413921dab6fd768b9d47ba37b0b4eea7b75c5f52dc161db93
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


def _find_pg_binary(name):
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
    initdb = _find_pg_binary("initdb")
    pg_ctl = _find_pg_binary("pg_ctl")
    if initdb is None or pg_ctl is None:
        pytest.fail("initdb and pg_ctl not found on PATH or under /usr/lib/postgresql/*/bin/")
    datadir = tempfile.mkdtemp(dir="/tmp")
    env = dict(os.environ)
    env["LC_ALL"] = "C"
    port = _free_port()
    started = False
    logfile = tempfile.mkstemp(dir="/tmp", suffix=".pglog")
    os.close(logfile[0])
    logpath = logfile[1]
    try:
        subprocess.run(
            [initdb, "-D", datadir, "-U", "factpull", "-A", "trust", "-E", "UTF8", "--no-sync"],
            env=env, check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        )
        opts = "-h 127.0.0.1 -p " + str(port) + " -k " + datadir + " -F"
        result = subprocess.run(
            [pg_ctl, "-D", datadir, "-w", "-o", opts, "-l", logpath, "start"],
            env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        )
        started = True
        if result.returncode != 0:
            log = ""
            try:
                with open(logpath, encoding="utf-8", errors="replace") as fh:
                    log = fh.read()
            except OSError:
                pass
            pytest.fail("pg_ctl start failed (exit " + str(result.returncode) + "): " + log)
        yield port
    finally:
        if started:
            subprocess.run(
                [pg_ctl, "-D", datadir, "-m", "immediate", "stop"],
                env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            )
        shutil.rmtree(datadir, ignore_errors=True)
        try:
            os.remove(logpath)
        except OSError:
            pass


def _query(port, sql):
    import psycopg

    with psycopg.connect(
        "host=127.0.0.1 port=" + str(port) + " user=factpull dbname=postgres", autocommit=True
    ) as conn:
        cur = conn.execute(sql)
        if cur.description is None:
            return None
        return [tuple(r) for r in cur.fetchall()]


def _write(path, text):
    with open(path, "w", encoding="utf-8", newline="") as fh:
        fh.write(text)


def _run_build(capsys, argv, repo_root):
    capsys.readouterr()
    code = build_task.main(argv, repo_root=repo_root)
    captured = capsys.readouterr()
    return (0 if code is None else int(code)), captured.out, captured.err


def test_cs_model_005(tmp_path, monkeypatch, capsys, pg_server):
    port = pg_server
    dmt = os.path.join(os.path.dirname(sys.executable), "dmt")
    assert os.path.isfile(dmt), "real dmt not found at " + dmt
    monkeypatch.setenv("FACTPULL_DMT", dmt)

    ws = tmp_path / "ws"
    (ws / "sources").mkdir(parents=True)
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
    _write(str(ws / "sources" / "accounts.csv"), "account_id,zone_id\n1,5\n2,6\n")
    zones = str(ws / "sources" / "zones.csv")
    _write(zones, "zone_id,label\n5,abc\n6,def\n")

    repo_root = _tool_root()
    base = ["build", "--workspace", str(ws)]

    code, out, err = _run_build(capsys, base, repo_root)
    assert code == 0, out + "\n" + err
    assert "Emptied" not in out

    _query(port, "create table public.mine (x integer)")
    _query(port, "insert into public.mine values (7)")

    code, out, err = _run_build(capsys, base + ["--force"], repo_root)
    assert code == 0, out + "\n" + err
    assert "Emptied" not in out

    assert _query(port, "select count(*) from public.accounts") == [(2,)]
    assert _query(port, "select zone_id, label from public.zones order by zone_id") == [
        (5, "abc"), (6, "def")]
    assert _query(port, "select count(*) from public.factpull_provenance") == [(8,)]

    # Second phase: label becomes numeric.
    _write(zones, "zone_id,label\n5,10\n6,20\n")
    code, out, err = _run_build(capsys, base, repo_root)
    assert code == 0, out + "\n" + err
    emptied = [line for line in out.splitlines() if line.startswith("Emptied 2 table(s) ")]
    assert emptied, out
    assert any("accounts" in line and "zones" in line for line in emptied), out
    rows = _query(port, "select zone_id, label from public.zones order by zone_id")
    assert [(int(a), int(b)) for a, b in rows] == [(5, 10), (6, 20)]
    assert _query(port, "select count(*) from public.accounts") == [(2,)]
    assert _query(port, "select x from public.mine") == [(7,)]

    # Third phase: a view blocks the change back to text.
    _query(port, "create view public.v as select label from public.zones")
    _write(zones, "zone_id,label\n5,abc\n6,def\n")
    code, out, err = _run_build(capsys, base, repo_root)
    assert code == 1, out + "\n" + err
    err_lines = err.rstrip("\n").splitlines()
    assert err_lines, err
    assert err_lines[-1] == "factpull: the tables are empty until the next successful build", err
    assert _query(port, "select count(*) from public.zones") == [(0,)]

    # Fourth phase: drop the view and build again.
    _query(port, "drop view public.v")
    code, out, err = _run_build(capsys, base, repo_root)
    assert code == 0, out + "\n" + err
    assert _query(port, "select zone_id, label from public.zones order by zone_id") == [
        (5, "abc"), (6, "def")]
    assert _query(port, "select x from public.mine") == [(7,)]