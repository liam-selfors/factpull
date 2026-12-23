# hotdocs-criterion: sha256:f9a3ffe95c5a2763c220b3c89e25060dcc2d62d070cbcfc0ab84d1c11b191c0d
import glob
import os
import shutil
import socket
import subprocess
import sys
import tempfile

import pytest

import build_task


EMPTY_LAST_LINE = "factpull: the tables are empty until the next successful build"


def _find_pg_tools():
    initdb = shutil.which("initdb")
    pg_ctl = shutil.which("pg_ctl")
    if initdb and pg_ctl:
        return initdb, pg_ctl
    for bindir in sorted(glob.glob("/usr/lib/postgresql/*/bin/"), reverse=True):
        cand_initdb = os.path.join(bindir, "initdb")
        cand_pg_ctl = os.path.join(bindir, "pg_ctl")
        if os.path.isfile(cand_initdb) and os.path.isfile(cand_pg_ctl):
            return cand_initdb, cand_pg_ctl
    return None, None


def _find_psql(initdb):
    cand = os.path.join(os.path.dirname(initdb), "psql")
    if os.path.isfile(cand):
        return cand
    found = shutil.which("psql")
    if found:
        return found
    for path in sorted(glob.glob("/usr/lib/postgresql/*/bin/psql"), reverse=True):
        return path
    return None


def _free_port():
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]
    finally:
        s.close()


@pytest.fixture
def real_dmt(monkeypatch):
    dmt = os.path.join(os.path.dirname(sys.executable), "dmt")
    if not os.path.isfile(dmt):
        pytest.fail("the real dmt command is missing: " + dmt)
    monkeypatch.setenv("FACTPULL_DMT", dmt)
    return dmt


class _Pg:
    def __init__(self, port, psql, env):
        self.port = port
        self.psql = psql
        self.env = env

    def query(self, sql):
        """Rows as lists of strings."""
        if self.psql:
            r = subprocess.run(
                [self.psql, "-h", "127.0.0.1", "-p", str(self.port), "-U", "factpull",
                 "-d", "postgres", "-X", "-A", "-t", "-F", "\t", "-v", "ON_ERROR_STOP=1", "-c", sql],
                env=self.env, capture_output=True, text=True, timeout=120,
            )
            assert r.returncode == 0, "psql failed for " + sql + ": " + r.stdout + r.stderr
            rows = []
            for line in r.stdout.splitlines():
                if line == "":
                    continue
                rows.append(line.split("\t"))
            return rows
        import psycopg
        with psycopg.connect(host="127.0.0.1", port=self.port, user="factpull",
                             dbname="postgres", autocommit=True) as conn:
            with conn.cursor() as cur:
                cur.execute(sql)
                if cur.description is None:
                    return []
                return [[("" if v is None else str(v)) for v in row] for row in cur.fetchall()]

    def execute(self, sql):
        self.query(sql)


@pytest.fixture
def pg_server():
    initdb, pg_ctl = _find_pg_tools()
    if not initdb or not pg_ctl:
        pytest.fail("initdb and pg_ctl not found with shutil.which or under /usr/lib/postgresql/*/bin/")
    psql = _find_psql(initdb)
    base = tempfile.mkdtemp(dir="/tmp")
    data = os.path.join(base, "data")
    logdir = tempfile.mkdtemp(dir="/tmp")
    log = os.path.join(logdir, "server.log")
    env = dict(os.environ)
    env["LC_ALL"] = "C"
    started = False
    try:
        r = subprocess.run(
            [initdb, "-D", data, "-U", "factpull", "-A", "trust", "-E", "UTF8", "--no-sync"],
            env=env, capture_output=True, text=True, timeout=300,
        )
        if r.returncode != 0:
            pytest.fail("initdb failed: " + r.stdout + r.stderr)
        port = _free_port()
        opts = "-h 127.0.0.1 -p " + str(port) + " -k " + base + " -F"
        started = True
        r = subprocess.run(
            [pg_ctl, "-D", data, "-l", log, "-w", "-o", opts, "start"],
            env=env, capture_output=True, text=True, timeout=300,
        )
        if r.returncode != 0:
            text = ""
            if os.path.exists(log):
                with open(log, encoding="utf-8", errors="replace") as f:
                    text = f.read()
            pytest.fail("pg_ctl start failed: " + r.stdout + r.stderr + text)
        yield _Pg(port, psql, env)
    finally:
        if started:
            subprocess.run(
                [pg_ctl, "-D", data, "-m", "immediate", "stop"],
                env=env, capture_output=True, text=True, timeout=120,
            )
        shutil.rmtree(base, ignore_errors=True)
        shutil.rmtree(logdir, ignore_errors=True)


def _build(capsys, repo_root, workspace, *extra):
    capsys.readouterr()
    code = build_task.main(["build", "--workspace", str(workspace)] + list(extra), repo_root=str(repo_root))
    out, err = capsys.readouterr()
    return code, out, err


def test_cs_model_005_postgres_rebuilds_empty_and_refill(tmp_path, capsys, real_dmt, pg_server, monkeypatch):
    pg = pg_server
    repo_root = tmp_path / "repo"
    repo_root.mkdir()
    ws = tmp_path / "ws"
    (ws / "sources").mkdir(parents=True)
    url = "postgresql://factpull@127.0.0.1:" + str(pg.port) + "/postgres"
    toml = (
        "[model]\n"
        + "provider = " + '"none"' + "\n"
        + "\n[output]\n"
        + "target = " + '"postgres"' + "\n"
        + "postgres_url = " + '"' + url + '"' + "\n"
        + "duckdb_path = " + '"factpull.duckdb"' + "\n"
    )
    (ws / "factpull.toml").write_text(toml, encoding="utf-8")
    (ws / "sources" / "accounts.csv").write_bytes(b"account_id,zone_id\n1,5\n2,6\n")
    zones = ws / "sources" / "zones.csv"
    zones.write_bytes(b"zone_id,label\n5,abc\n6,def\n")
    monkeypatch.chdir(ws)

    code, out, err = _build(capsys, repo_root, ws)
    assert code == 0, "first build failed:\n" + out + "\n" + err
    assert "Emptied" not in out

    pg.execute("create table public.mine (x integer)")
    pg.execute("insert into public.mine values (7)")

    code, out, err = _build(capsys, repo_root, ws, "--force")
    assert code == 0, "forced build failed:\n" + out + "\n" + err
    assert "Emptied" not in out
    assert pg.query("select count(*) from public.accounts") == [["2"]]
    assert pg.query("select zone_id, label from public.zones order by zone_id") == [["5", "abc"], ["6", "def"]]
    assert pg.query("select count(*) from public.factpull_provenance") == [["8"]]

    zones.write_bytes(b"zone_id,label\n5,10\n6,20\n")
    code, out, err = _build(capsys, repo_root, ws)
    assert code == 0, "build after type change failed:\n" + out + "\n" + err
    emptied = [line for line in out.splitlines() if line.startswith("Emptied 2 table(s) ")]
    assert emptied, "no Emptied line in:\n" + out
    assert "accounts" in emptied[0]
    assert "zones" in emptied[0]
    rows = pg.query("select zone_id, label from public.zones order by zone_id")
    assert [(int(a), int(b)) for a, b in rows] == [(5, 10), (6, 20)]
    assert pg.query("select count(*) from public.accounts") == [["2"]]
    assert pg.query("select x from public.mine") == [["7"]]

    pg.execute("create view public.v as select label from public.zones")
    zones.write_bytes(b"zone_id,label\n5,abc\n6,def\n")
    code, out, err = _build(capsys, repo_root, ws)
    assert code == 1, "expected exit 1:\n" + out + "\n" + err
    err_lines = [line for line in err.splitlines() if line.strip() != ""]
    assert err_lines, "no stderr"
    assert err_lines[-1] == EMPTY_LAST_LINE
    assert pg.query("select count(*) from public.zones") == [["0"]]

    pg.execute("drop view public.v")
    code, out, err = _build(capsys, repo_root, ws)
    assert code == 0, "build after dropping view failed:\n" + out + "\n" + err
    assert pg.query("select zone_id, label from public.zones order by zone_id") == [["5", "abc"], ["6", "def"]]
    assert pg.query("select x from public.mine") == [["7"]]