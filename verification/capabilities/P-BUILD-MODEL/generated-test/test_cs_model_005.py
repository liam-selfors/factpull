# hotdocs-criterion: sha256:1f347c884fd09b0e1d03013e09d4a172a19da6a7fc67457688918417f26c45ad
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
        pytest.fail("initdb and pg_ctl not found (PATH or /usr/lib/postgresql/*/bin/)")

    env = dict(os.environ)
    env["LC_ALL"] = "C"
    data_dir = tempfile.mkdtemp(dir="/tmp")
    port = _free_port()
    started = False
    try:
        r = subprocess.run(
            [initdb, "-D", data_dir, "-U", "factpull", "-A", "trust", "-E", "UTF8", "--no-sync"],
            env=env, capture_output=True, text=True,
        )
        assert r.returncode == 0, "initdb failed: " + r.stdout + r.stderr
        opts = "-h 127.0.0.1 -p " + str(port) + " -k " + data_dir + " -F"
        started = True
        r = subprocess.run(
            [pg_ctl, "-D", data_dir, "-w", "-o", opts, "-l", os.path.join(data_dir, "server.log"), "start"],
            env=env, capture_output=True, text=True,
        )
        assert r.returncode == 0, "pg_ctl start failed: " + r.stdout + r.stderr
        yield "postgresql://factpull@127.0.0.1:" + str(port) + "/postgres"
    finally:
        if started:
            subprocess.run(
                [pg_ctl, "-D", data_dir, "-m", "immediate", "stop"],
                env=env, capture_output=True, text=True,
            )
        shutil.rmtree(data_dir, ignore_errors=True)


def _sql(url, statement):
    import psycopg

    with psycopg.connect(url, autocommit=True) as conn:
        with conn.cursor() as cur:
            cur.execute(statement)
            if cur.description is not None:
                return [tuple(row) for row in cur.fetchall()]
            return None


def _build(capsys, ws, *extra):
    capsys.readouterr()
    code = build_task.main(["build", "--workspace", ws] + list(extra), repo_root=_tool_root())
    out, err = capsys.readouterr()
    return int(code or 0), out, err


def test_cs_model_005_postgres_rebuilds_with_changed_types(tmp_path, monkeypatch, capsys, pg_server):
    dmt = os.path.join(os.path.dirname(sys.executable), "dmt")
    if not os.path.isfile(dmt):
        pytest.fail("real dmt not found at " + dmt)
    monkeypatch.setenv("FACTPULL_DMT", dmt)

    url = pg_server
    ws = tmp_path / "ws"
    sources = ws / "sources"
    sources.mkdir(parents=True)
    (ws / "factpull.toml").write_text(
        "[model]\n"
        "provider = \"none\"\n"
        "\n"
        "[output]\n"
        "target = \"postgres\"\n"
        "postgres_url = " + '"' + url + '"' + "\n",
        encoding="utf-8",
    )
    (sources / "accounts.csv").write_text("account_id,zone_id\n1,5\n2,6\n", encoding="utf-8")
    (sources / "zones.csv").write_text("zone_id,label\n5,abc\n6,def\n", encoding="utf-8")
    monkeypatch.chdir(ws)
    wss = str(ws)

    code, out, err = _build(capsys, wss)
    assert code == 0, out + err
    assert "Emptied" not in out

    _sql(url, "create table public.mine (x integer)")
    _sql(url, "insert into public.mine values (7)")

    code, out, err = _build(capsys, wss, "--force")
    assert code == 0, out + err
    assert "Emptied" not in out

    assert _sql(url, "select count(*) from public.accounts") == [(2,)]
    assert _sql(url, "select zone_id, label from public.zones order by zone_id") == [(5, "abc"), (6, "def")]
    assert _sql(url, "select count(*) from public.factpull_provenance") == [(8,)]

    (sources / "zones.csv").write_text("zone_id,label\n5,10\n6,20\n", encoding="utf-8")
    code, out, err = _build(capsys, wss)
    assert code == 0, out + err
    emptied = [line for line in out.splitlines() if line.startswith("Emptied 2 table(s) ")]
    assert emptied, out
    assert any("accounts" in line and "zones" in line for line in emptied), out
    assert _sql(url, "select zone_id, label from public.zones order by zone_id") == [(5, 10), (6, 20)]
    assert _sql(url, "select count(*) from public.accounts") == [(2,)]
    assert _sql(url, "select x from public.mine") == [(7,)]

    _sql(url, "create view public.v as select label from public.zones")
    (sources / "zones.csv").write_text("zone_id,label\n5,abc\n6,def\n", encoding="utf-8")
    code, out, err = _build(capsys, wss)
    assert code == 1, out + err
    err_lines = [line for line in err.splitlines() if line.strip()]
    assert err_lines, err
    assert err_lines[-1] == "factpull: the tables are empty until the next successful build", err
    assert _sql(url, "select count(*) from public.zones") == [(0,)]

    _sql(url, "drop view public.v")
    code, out, err = _build(capsys, wss)
    assert code == 0, out + err
    assert _sql(url, "select zone_id, label from public.zones order by zone_id") == [(5, "abc"), (6, "def")]
    assert _sql(url, "select x from public.mine") == [(7,)]