# hotdocs-criterion: sha256:824513eac170936bf443efd23c4830b363fb8ade0f01941cb8ca4b0ea8f037bd
"""AC-LOAD-012: empty_tables empties Factpull's tables only when a changed table
holds a row, refuses foreign keys from other tables, never uses CASCADE, and
changes nothing when it raises LoadError."""

import glob
import os
import shutil
import socket
import subprocess
import tempfile
import time

import pytest

import record_loader


# ---------------------------------------------------------------------------
# A real PostgreSQL server, started in a temporary directory on a free port,
# stopped and removed afterwards.
# ---------------------------------------------------------------------------


def _free_port():
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    return port


def _find_bindir():
    candidates = []
    pg_ctl = shutil.which("pg_ctl")
    if pg_ctl:
        candidates.append(os.path.dirname(os.path.realpath(pg_ctl)))
        candidates.append(os.path.dirname(pg_ctl))
    pg_config = shutil.which("pg_config")
    if pg_config:
        try:
            out = subprocess.run(
                [pg_config, "--bindir"], capture_output=True, text=True, check=True
            ).stdout.strip()
            candidates.append(out)
        except Exception:
            pass
    for pattern in (
        "/opt/homebrew/opt/postgresql*/bin",
        "/usr/local/opt/postgresql*/bin",
        "/opt/homebrew/Cellar/postgresql*/*/bin",
        "/usr/local/Cellar/postgresql*/*/bin",
        "/usr/lib/postgresql/*/bin",
        "/usr/local/pgsql/bin",
        "/Applications/Postgres.app/Contents/Versions/*/bin",
    ):
        candidates.extend(sorted(glob.glob(pattern), reverse=True))
    for d in candidates:
        if all(
            os.path.isfile(os.path.join(d, b))
            for b in ("pg_ctl", "initdb", "psql", "postgres")
        ):
            return d
    for d in candidates:
        if all(os.path.isfile(os.path.join(d, b)) for b in ("pg_ctl", "initdb", "psql")):
            return d
    return None


def _clean_env():
    env = dict(os.environ)
    for k in list(env):
        if k.startswith("PG"):
            del env[k]
    env["LC_ALL"] = "C"
    env["LANG"] = "C"
    return env


class _Server:
    def __init__(self, bindir, url):
        self.bindir = bindir
        self.url = url

    def psql(self, sql):
        env = _clean_env()
        env["PGCONNECT_TIMEOUT"] = "10"
        result = subprocess.run(
            [
                os.path.join(self.bindir, "psql"),
                "-X",
                "-q",
                "-A",
                "-t",
                "-F",
                "|",
                "-v",
                "ON_ERROR_STOP=1",
                "-d",
                self.url,
                "-c",
                sql,
            ],
            capture_output=True,
            text=True,
            env=env,
        )
        assert result.returncode == 0, "psql failed: " + result.stderr
        return [line for line in result.stdout.splitlines() if line != ""]


def _read(path):
    try:
        with open(path, "r", encoding="utf-8", errors="replace") as fh:
            return fh.read()
    except OSError:
        return ""


@pytest.fixture(scope="module")
def pg():
    bindir = _find_bindir()
    if bindir is None:
        pytest.skip("PostgreSQL server binaries (initdb, pg_ctl, psql) not found")
    env = _clean_env()
    root = tempfile.mkdtemp(prefix="acload012_")
    # A short directory for the server's Unix socket and lock file: the
    # default temporary directory on macOS is too long for a socket path.
    sockdir = tempfile.mkdtemp(prefix="pg012", dir="/tmp")
    data = os.path.join(root, "data")
    started = False
    errors = []
    try:
        init = subprocess.run(
            [
                os.path.join(bindir, "initdb"),
                "-D",
                data,
                "-U",
                "postgres",
                "-A",
                "trust",
                "-E",
                "UTF8",
                "--no-locale",
            ],
            capture_output=True,
            text=True,
            env=env,
        )
        assert init.returncode == 0, "initdb failed: " + init.stdout + init.stderr
        port = None
        for attempt in range(5):
            port = _free_port()
            log = os.path.join(root, "server" + str(attempt) + ".log")
            opts = (
                "-p " + str(port)
                + " -k " + sockdir
                + " -c listen_addresses=127.0.0.1"
                + " -c fsync=off"
                + " -c shared_buffers=16MB"
                + " -c max_connections=20"
            )
            res = subprocess.run(
                [
                    os.path.join(bindir, "pg_ctl"),
                    "-D",
                    data,
                    "-l",
                    log,
                    "-o",
                    opts,
                    "-w",
                    "-t",
                    "60",
                    "start",
                ],
                capture_output=True,
                text=True,
                env=env,
            )
            if res.returncode == 0:
                started = True
                break
            errors.append(
                "attempt " + str(attempt) + ": " + res.stdout + res.stderr
                + "\nlog:\n" + _read(log)
            )
            subprocess.run(
                [os.path.join(bindir, "pg_ctl"), "-D", data, "-m", "immediate", "-w", "stop"],
                capture_output=True,
                text=True,
                env=env,
            )
            time.sleep(0.5)
        assert started, "could not start PostgreSQL:\n" + "\n".join(errors)
        url = "postgresql://postgres@127.0.0.1:" + str(port) + "/postgres"
        yield _Server(bindir, url)
    finally:
        if started:
            subprocess.run(
                [os.path.join(bindir, "pg_ctl"), "-D", data, "-m", "immediate", "-w", "stop"],
                capture_output=True,
                text=True,
                env=env,
            )
        shutil.rmtree(root, ignore_errors=True)
        shutil.rmtree(sockdir, ignore_errors=True)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _rows(pg, table):
    return pg.psql('SELECT * FROM public."' + table + '" ORDER BY 1')


def _snapshot(pg, tables):
    return {t: _rows(pg, t) for t in tables}


BASE_TABLES = ["a", "b", "c", "factpull_provenance", "mine"]


def _setup(pg):
    pg.psql(
        "DROP TABLE IF EXISTS public.remark, public.b, public.a, public.c, "
        "public.factpull_provenance, public.mine, public.not_there CASCADE; "
        "CREATE TABLE public.a (id INTEGER PRIMARY KEY); "
        "INSERT INTO public.a VALUES (1); "
        "CREATE TABLE public.b (id INTEGER, a_id INTEGER, "
        "CONSTRAINT fk_a FOREIGN KEY (a_id) REFERENCES public.a (id)); "
        "INSERT INTO public.b VALUES (1, 1); "
        "CREATE TABLE public.c (id INTEGER); "
        "CREATE TABLE public.factpull_provenance (entity VARCHAR); "
        "INSERT INTO public.factpull_provenance VALUES ('x'); "
        "CREATE TABLE public.mine (x INTEGER); "
        "INSERT INTO public.mine VALUES (7);"
    )


# ---------------------------------------------------------------------------
# Tests
# ---------------------------------------------------------------------------


def test_empty_tables_only_when_needed_refuses_outside_fks_and_empties(pg):
    _setup(pg)
    before = _snapshot(pg, BASE_TABLES)
    assert before["a"] == ["1"]
    assert before["b"] == ["1|1"]
    assert before["c"] == []
    assert before["factpull_provenance"] == ["x"]
    assert before["mine"] == ["7"]

    # No changed table exists and holds a row: nothing changes, [] returned.
    assert list(record_loader.empty_tables(pg.url, "public", [], ["a", "b", "c"])) == []
    assert _snapshot(pg, BASE_TABLES) == before

    assert list(record_loader.empty_tables(pg.url, "public", ["c"], ["a", "b", "c"])) == []
    assert _snapshot(pg, BASE_TABLES) == before

    assert (
        list(
            record_loader.empty_tables(
                pg.url, "public", ["not_there"], ["a", "b", "c", "not_there"]
            )
        )
        == []
    )
    assert _snapshot(pg, BASE_TABLES) == before

    # A foreign key from a table that is not one of Factpull's is refused.
    pg.psql(
        "CREATE TABLE public.remark (a_id INTEGER, "
        "CONSTRAINT fk_remark FOREIGN KEY (a_id) REFERENCES public.a (id)); "
        "INSERT INTO public.remark VALUES (1);"
    )
    with_remark = BASE_TABLES + ["remark"]
    before_remark = _snapshot(pg, with_remark)
    assert before_remark["remark"] == ["1"]

    with pytest.raises(record_loader.LoadError) as excinfo:
        record_loader.empty_tables(pg.url, "public", ["a"], ["a", "b", "c"])
    assert "table public.remark refers to public.a (foreign key fk_remark)" in str(
        excinfo.value
    )
    assert _snapshot(pg, with_remark) == before_remark

    # Without that foreign key, the existing Factpull tables are emptied.
    pg.psql("DROP TABLE public.remark;")
    result = record_loader.empty_tables(
        pg.url, "public", ["a"], ["a", "b", "c", "not_there"]
    )
    assert list(result) == ["a", "b"]
    assert _rows(pg, "a") == []
    assert _rows(pg, "b") == []
    assert _rows(pg, "c") == []
    assert _rows(pg, "factpull_provenance") == []
    assert _rows(pg, "mine") == ["7"]


def test_empty_tables_unreachable_server_raises_load_error():
    port = _free_port()
    url = "postgresql://postgres@127.0.0.1:" + str(port) + "/postgres?connect_timeout=5"
    with pytest.raises(record_loader.LoadError):
        record_loader.empty_tables(url, "public", ["a"], ["a", "b", "c"])