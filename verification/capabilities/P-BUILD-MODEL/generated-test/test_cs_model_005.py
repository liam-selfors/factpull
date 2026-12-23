# hotdocs-criterion: sha256:204b1918fb7dfcef5037ca9637a7eb00e9848b16519d898682cccba2c4e7b75e
"""CS-MODEL-005: a PostgreSQL build empties Factpull's tables only when the
new model needs it, never touches the user's own tables, and says so when a
failed apply leaves the tables empty."""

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
        pytest.fail("initdb and pg_ctl not found with shutil.which or under /usr/lib/postgresql/*/bin/")
    import psycopg  # noqa: F401  (real psycopg, never faked)

    data_dir = tempfile.mkdtemp(dir="/tmp")
    env = dict(os.environ)
    env["LC_ALL"] = "C"
    port = _free_port()
    started = False
    try:
        r = subprocess.run(
            [initdb, "-D", data_dir, "-U", "factpull", "-A", "trust", "-E", "UTF8", "--no-sync"],
            env=env, capture_output=True, text=True, timeout=300,
        )
        if r.returncode != 0:
            pytest.fail("initdb failed:\n" + r.stdout + "\n" + r.stderr)
        options = "-h 127.0.0.1 -p " + str(port) + " -k " + data_dir + " -F"
        started = True
        r = subprocess.run(
            [pg_ctl, "-w", "-D", data_dir, "-l", os.path.join(data_dir, "server.log"),
             "-o", options, "start"],
            env=env, capture_output=True, text=True, timeout=300,
        )
        if r.returncode != 0:
            log = ""
            try:
                with open(os.path.join(data_dir, "server.log"), encoding="utf-8", errors="replace") as f:
                    log = f.read()
            except OSError:
                pass
            pytest.fail("pg_ctl start failed:\n" + r.stdout + "\n" + r.stderr + "\n" + log)
        yield port
    finally:
        if started:
            subprocess.run(
                [pg_ctl, "-D", data_dir, "-m", "immediate", "stop"],
                env=env, capture_output=True, text=True, timeout=120,
            )
        shutil.rmtree(data_dir, ignore_errors=True)


def _conninfo(port):
    return "host=127.0.0.1 port=" + str(port) + " user=factpull dbname=postgres"


def _sql(port, statement):
    import psycopg

    with psycopg.connect(_conninfo(port), autocommit=True) as conn:
        with conn.cursor() as cur:
            cur.execute(statement)
            if cur.description is not None:
                return [tuple(row) for row in cur.fetchall()]
            return None


def _write(path, text):
    with open(path, "w", encoding="utf-8", newline="") as f:
        f.write(text)


def _build(capsys, workspace, *extra):
    capsys.readouterr()
    rc = build_task.main(["build", "--workspace", workspace, *extra], repo_root=_tool_root())
    out = capsys.readouterr()
    return (0 if rc is None else int(rc)), out.out, out.err


def test_cs_model_005_postgres_rebuild_empties_only_when_needed(pg_server, tmp_path, monkeypatch, capsys):
    dmt = os.path.join(os.path.dirname(sys.executable), "dmt")
    if not os.path.isfile(dmt):
        pytest.fail("the real dmt is missing at " + dmt)
    monkeypatch.setenv("FACTPULL_DMT", dmt)

    port = pg_server
    workspace = tmp_path / "ws"
    sources = workspace / "sources"
    sources.mkdir(parents=True)
    url = "postgresql://factpull@127.0.0.1:" + str(port) + "/postgres"
    toml = (
        "[model]\n"
        "provider = \"none\"\n"
        "\n"
        "[output]\n"
        "target = \"postgres\"\n"
        "postgres_url = " + '"' + url + '"' + "\n"
    )
    _write(str(workspace / "factpull.toml"), toml)
    _write(str(sources / "accounts.csv"), "account_id,zone_id\n1,5\n2,6\n")
    _write(str(sources / "zones.csv"), "zone_id,label\n5,abc\n6,def\n")
    monkeypatch.chdir(str(workspace))
    ws = str(workspace)

    # First build, the user's own table, then a forced rebuild.
    rc, out, err = _build(capsys, ws)
    assert rc == 0, "first build failed:\n" + out + "\n" + err
    assert "Emptied" not in out

    _sql(port, "create table public.mine (x integer)")
    _sql(port, "insert into public.mine values (7)")

    rc, out, err = _build(capsys, ws, "--force")
    assert rc == 0, "forced build failed:\n" + out + "\n" + err
    assert "Emptied" not in out

    assert _sql(port, "select count(*) from public.accounts") == [(2,)]
    assert _sql(port, "select zone_id, label from public.zones order by zone_id") == [(5, "abc"), (6, "def")]
    assert _sql(port, "select count(*) from public.factpull_provenance") == [(8,)]

    # A type change: the tables are emptied and reloaded, mine is untouched.
    _write(str(sources / "zones.csv"), "zone_id,label\n5,10\n6,20\n")
    rc, out, err = _build(capsys, ws)
    assert rc == 0, "build after type change failed:\n" + out + "\n" + err
    emptied = [line for line in out.splitlines() if line.startswith("Emptied 2 table(s) ")]
    assert len(emptied) == 1, out
    assert "accounts" in emptied[0]
    assert "zones" in emptied[0]
    assert _sql(port, "select zone_id, label from public.zones order by zone_id") == [(5, 10), (6, 20)]
    assert _sql(port, "select count(*) from public.accounts") == [(2,)]
    assert _sql(port, "select x from public.mine") == [(7,)]

    # A view blocks the change back: apply fails after the tables were emptied.
    _sql(port, "create view public.v as select label from public.zones")
    _write(str(sources / "zones.csv"), "zone_id,label\n5,abc\n6,def\n")
    rc, out, err = _build(capsys, ws)
    assert rc == 1, "expected exit 1:\n" + out + "\n" + err
    err_lines = [line for line in err.splitlines() if line.strip() != ""]
    assert err_lines, "no stderr"
    assert err_lines[-1] == "factpull: the tables are empty until the next successful build", err
    assert _sql(port, "select zone_id, label from public.zones") == []

    # With the view gone the next build succeeds.
    _sql(port, "drop view public.v")
    rc, out, err = _build(capsys, ws)
    assert rc == 0, "build after dropping the view failed:\n" + out + "\n" + err
    assert _sql(port, "select zone_id, label from public.zones order by zone_id") == [(5, "abc"), (6, "def")]
    assert _sql(port, "select x from public.mine") == [(7,)]