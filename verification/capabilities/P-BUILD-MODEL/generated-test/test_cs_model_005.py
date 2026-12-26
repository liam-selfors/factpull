# hotdocs-criterion: sha256:ede214b1719ee357943a88e249b65ea8169ea083cc57747bc088644498921886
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


def _find_pg_binary(name):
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


@pytest.fixture
def pg_server():
    initdb = _find_pg_binary("initdb")
    pg_ctl = _find_pg_binary("pg_ctl")
    if initdb is None or pg_ctl is None:
        pytest.fail("initdb and pg_ctl were not found (shutil.which or /usr/lib/postgresql/*/bin/)")
    import psycopg  # real psycopg, never faked  # noqa: F401

    base = tempfile.mkdtemp(dir="/tmp")
    data = os.path.join(base, "data")
    log = os.path.join(base, "server.log")
    env = dict(os.environ)
    env["LC_ALL"] = "C"
    port = _free_port()
    started = False
    try:
        r = subprocess.run(
            [initdb, "-D", data, "-U", "factpull", "-A", "trust", "-E", "UTF8", "--no-sync"],
            env=env, capture_output=True, text=True,
        )
        if r.returncode != 0:
            pytest.fail("initdb failed: " + r.stdout + r.stderr)
        opts = "-h 127.0.0.1 -p " + str(port) + " -k " + base + " -F"
        r = subprocess.run(
            [pg_ctl, "-D", data, "-w", "-l", log, "-o", opts, "start"],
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
                [pg_ctl, "-D", data, "-m", "immediate", "stop"],
                env=env, capture_output=True, text=True,
            )
        shutil.rmtree(base, ignore_errors=True)


def test_cs_model_005(pg_server, tmp_path, monkeypatch, capsys):
    import psycopg

    port = pg_server
    dmt = os.path.join(os.path.dirname(sys.executable), "dmt")
    if not os.path.isfile(dmt):
        pytest.fail("the real dmt command is missing at " + dmt)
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
        "postgres_url = " + json.dumps(url) + "\n"
        "duckdb_path = " + json.dumps(str(tmp_path / "factpull.duckdb")) + "\n"
    )
    (ws / "factpull.toml").write_text(toml, encoding="utf-8")
    (sources / "accounts.csv").write_text("account_id,zone_id\n1,5\n2,6\n", encoding="utf-8")
    (sources / "zones.csv").write_text("zone_id,label\n5,abc\n6,def\n", encoding="utf-8")

    repo_root = _tool_root()
    conninfo = "host=127.0.0.1 port=" + str(port) + " user=factpull dbname=postgres"

    def sql(statement):
        with psycopg.connect(conninfo, autocommit=True) as conn:
            with conn.cursor() as cur:
                cur.execute(statement)
                if cur.description is not None:
                    return [tuple(r) for r in cur.fetchall()]
                return None

    def build(*extra):
        capsys.readouterr()
        code = build_task.main(["build", "--workspace", str(ws), *extra], repo_root=repo_root)
        captured = capsys.readouterr()
        return code, captured.out, captured.err

    # First build, then the user's own table, then a forced build.
    code, out, err = build()
    assert code == 0, out + err
    assert "Emptied" not in out

    sql("create table public.mine (x integer)")
    sql("insert into public.mine values (7)")

    code, out, err = build("--force")
    assert code == 0, out + err
    assert "Emptied" not in out
    assert sql("select count(*) from public.accounts") == [(2,)]
    assert sql("select zone_id, label from public.zones order by zone_id") == [(5, "abc"), (6, "def")]
    assert sql("select count(*) from public.factpull_provenance") == [(8,)]

    # Labels become numbers: the tables must be emptied to apply the new model.
    (sources / "zones.csv").write_text("zone_id,label\n5,10\n6,20\n", encoding="utf-8")
    code, out, err = build()
    assert code == 0, out + err
    emptied = [line for line in out.splitlines() if line.startswith("Emptied 2 table(s) ")]
    assert emptied, out
    assert any("accounts" in line and "zones" in line for line in emptied), out
    assert sql("select zone_id, label from public.zones order by zone_id") == [(5, 10), (6, 20)]
    assert sql("select count(*) from public.accounts") == [(2,)]
    assert sql("select x from public.mine") == [(7,)]

    # A view on zones blocks the change: the build fails with the tables empty.
    sql("create view public.v as select label from public.zones")
    (sources / "zones.csv").write_text("zone_id,label\n5,abc\n6,def\n", encoding="utf-8")
    code, out, err = build()
    assert code == 1, out + err
    err_lines = [line for line in err.splitlines() if line.strip() != ""]
    assert err_lines, err
    assert err_lines[-1] == "factpull: the tables are empty until the next successful build", err
    assert sql("select count(*) from public.zones") == [(0,)]

    # Once the view is gone, the build succeeds again.
    sql("drop view public.v")
    code, out, err = build()
    assert code == 0, out + err
    assert sql("select zone_id, label from public.zones order by zone_id") == [(5, "abc"), (6, "def")]
    assert sql("select x from public.mine") == [(7,)]