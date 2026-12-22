# hotdocs-criterion: sha256:e422b072f527ea43f28344c75696aa540433f8109fa4199a265d8b35b64f4d48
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


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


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


@pytest.fixture
def pg_server():
    initdb = _find_pg_tool("initdb")
    pg_ctl = _find_pg_tool("pg_ctl")
    if not initdb or not pg_ctl:
        pytest.fail("initdb and pg_ctl not found with shutil.which or in /usr/lib/postgresql/*/bin/")
    import psycopg  # noqa: F401  (real psycopg, never faked)

    base = tempfile.mkdtemp(dir="/tmp")
    data = os.path.join(base, "data")
    env = dict(os.environ)
    env["LC_ALL"] = "C"
    started = False
    try:
        r = subprocess.run(
            [initdb, "-D", data, "-U", "factpull", "-A", "trust", "-E", "UTF8", "--no-sync"],
            env=env, capture_output=True, text=True,
        )
        assert r.returncode == 0, r.stdout + r.stderr
        port = _free_port()
        opts = "-h 127.0.0.1 -p " + str(port) + " -k " + base + " -F"
        r = subprocess.run(
            [pg_ctl, "-w", "-D", data, "-o", opts, "-l", os.path.join(base, "server.log"), "start"],
            env=env, capture_output=True, text=True,
        )
        started = True
        if r.returncode != 0:
            log = ""
            try:
                with open(os.path.join(base, "server.log"), encoding="utf-8", errors="replace") as f:
                    log = f.read()
            except OSError:
                pass
            pytest.fail("pg_ctl start failed: " + r.stdout + r.stderr + log)
        yield port
    finally:
        if started:
            subprocess.run(
                [pg_ctl, "-D", data, "-m", "immediate", "stop"],
                env=env, capture_output=True, text=True,
            )
        shutil.rmtree(base, ignore_errors=True)


def test_cs_model_005_postgres_emptying(tmp_path, monkeypatch, capsys, pg_server):
    import psycopg

    dmt = os.path.join(os.path.dirname(sys.executable), "dmt")
    if not os.path.isfile(dmt):
        pytest.fail("real dmt not found at " + dmt)
    monkeypatch.setenv("FACTPULL_DMT", dmt)

    port = pg_server
    conninfo = "host=127.0.0.1 port=" + str(port) + " user=factpull dbname=postgres"
    url = "postgresql://factpull@127.0.0.1:" + str(port) + "/postgres"

    ws = tmp_path / "ws"
    sources = ws / "sources"
    sources.mkdir(parents=True)
    toml = (
        "[model]\n"
        "provider = \"none\"\n"
        "\n"
        "[output]\n"
        "target = \"postgres\"\n"
        "postgres_url = " + '"' + url + '"' + "\n"
    )
    (ws / "factpull.toml").write_text(toml, encoding="utf-8")
    (sources / "accounts.csv").write_text("account_id,zone_id\n1,5\n2,6\n", encoding="utf-8")
    (sources / "zones.csv").write_text("zone_id,label\n5,abc\n6,def\n", encoding="utf-8")

    repo_root = _tool_root()

    def build(*extra):
        code = build_task.main(["build", "--workspace", str(ws)] + list(extra), repo_root=repo_root)
        out = capsys.readouterr()
        return (0 if code is None else int(code)), out.out, out.err

    def query(sql):
        with psycopg.connect(conninfo, autocommit=True) as conn:
            with conn.cursor() as cur:
                cur.execute(sql)
                if cur.description is None:
                    return None
                return [tuple(r) for r in cur.fetchall()]

    def zones():
        return query("select zone_id, label from public.zones order by zone_id")

    def count(table):
        return query("select count(*) from public." + table)[0][0]

    # First build, test-made table, forced build
    code, out, err = build()
    assert code == 0, out + err
    assert "Emptied" not in out

    query("create table public.mine (x integer)")
    query("insert into public.mine values (7)")

    code, out, err = build("--force")
    assert code == 0, out + err
    assert "Emptied" not in out
    assert count("accounts") == 2
    assert zones() == [(5, "abc"), (6, "def")]
    assert count("factpull_provenance") == 8

    # Label becomes a number: tables are emptied and reloaded
    (sources / "zones.csv").write_text("zone_id,label\n5,10\n6,20\n", encoding="utf-8")
    code, out, err = build()
    assert code == 0, out + err
    emptied = [line for line in out.splitlines() if line.startswith("Emptied 2 table(s) ")]
    assert emptied, out
    assert "accounts" in emptied[0] and "zones" in emptied[0]
    assert zones() == [(5, 10), (6, 20)]
    assert count("accounts") == 2
    assert query("select x from public.mine") == [(7,)]

    # A view blocks the type change: apply fails after emptying
    query("create view public.v as select label from public.zones")
    (sources / "zones.csv").write_text("zone_id,label\n5,abc\n6,def\n", encoding="utf-8")
    code, out, err = build()
    assert code == 1, out + err
    err_lines = [line for line in err.splitlines() if line.strip()]
    assert err_lines, err
    assert err_lines[-1] == "factpull: the tables are empty until the next successful build"
    assert count("zones") == 0

    # Drop the view: next build succeeds
    query("drop view public.v")
    code, out, err = build()
    assert code == 0, out + err
    assert zones() == [(5, "abc"), (6, "def")]
    assert query("select x from public.mine") == [(7,)]