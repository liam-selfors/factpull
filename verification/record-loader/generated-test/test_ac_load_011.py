# hotdocs-criterion: sha256:c1e7a66f0213c0e1259a93e6d5b4f998a0a44f15b2b5c048ce6c48ad51f3b0cf
"""AC-LOAD-011 (covers R-LOAD-006): loading into a real PostgreSQL server.

Tables that refer to each other load twice in a row. A broken foreign key
rolls the load back. A foreign key from a table outside the build is refused
with an exact message, and nothing changes.
"""

import glob
import os
import shutil
import socket
import subprocess
import tempfile

import pytest

import record_loader


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _find_tool(name):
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


def _pg_env():
    env = dict(os.environ)
    env["LC_ALL"] = "C"
    return env


def _batches(first_zone_row=None):
    zone_rows = [["1", "2", "2"], ["2", None, "1"]]
    if first_zone_row is not None:
        zone_rows = [list(first_zone_row), ["2", None, "1"]]
    accounts = record_loader.RowBatch(
        entity="accounts",
        columns=["account_id", "zone_id"],
        types=["integer", "integer"],
        rows=[["1", "2"], ["2", "1"]],
        provenance=[
            record_loader.ProvenanceRow(
                entity="accounts",
                entity_key="1",
                field="zone_id",
                source_id="sources/accounts.csv",
                location="row 1, column zone_id",
                quote="2",
                confidence=1.0,
            )
        ],
    )
    zones = record_loader.RowBatch(
        entity="zones",
        columns=["zone_id", "parent_id", "main_account"],
        types=["integer", "integer", "integer"],
        rows=zone_rows,
        provenance=[
            record_loader.ProvenanceRow(
                entity="zones",
                entity_key="1",
                field="parent_id",
                source_id="sources/zones.csv",
                location="row 1, column parent_id",
                quote="2",
                confidence=1.0,
            )
        ],
    )
    return [accounts, zones]


ACCOUNTS_SQL = "SELECT account_id, zone_id FROM public.accounts ORDER BY account_id"
ZONES_SQL = "SELECT zone_id, parent_id, main_account FROM public.zones ORDER BY zone_id"
PROV_SQL = (
    "SELECT entity, entity_key, field, source_id, location, quote, confidence "
    "FROM public.factpull_provenance ORDER BY entity, entity_key, field"
)
MINE_SQL = "SELECT x FROM public.mine ORDER BY x"
REMARK_SQL = "SELECT zone_id FROM notes.remark ORDER BY zone_id"

EXPECTED_ACCOUNTS = [(1, 2), (2, 1)]
EXPECTED_ZONES = [(1, 2, 2), (2, None, 1)]
EXPECTED_COUNTS = {"accounts": 2, "zones": 2, "factpull_provenance": 2}


def _rows(conn, sql):
    return [tuple(r) for r in conn.execute(sql).fetchall()]


def test_ac_load_011_postgres_tables_referring_to_each_other():
    initdb = _find_tool("initdb")
    pg_ctl = _find_tool("pg_ctl")
    if initdb is None or pg_ctl is None:
        pytest.fail("initdb and pg_ctl are required (PATH or /usr/lib/postgresql/*/bin/)")

    import psycopg  # a real psycopg; failing to import fails the test

    base = tempfile.mkdtemp(dir="/tmp")
    data_dir = os.path.join(base, "data")
    log_file = os.path.join(base, "server.log")
    env = _pg_env()
    started = False
    try:
        subprocess.run(
            [initdb, "-D", data_dir, "-U", "factpull", "-A", "trust", "-E", "UTF8", "--no-sync"],
            check=True,
            env=env,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
        )
        port = _free_port()
        options = "-h 127.0.0.1 -p " + str(port) + " -k " + base + " -F"
        started = True
        result = subprocess.run(
            [pg_ctl, "-w", "-D", data_dir, "-l", log_file, "-o", options, "start"],
            env=env,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
        )
        if result.returncode != 0:
            log_text = ""
            if os.path.exists(log_file):
                with open(log_file, encoding="utf-8", errors="replace") as fh:
                    log_text = fh.read()
            pytest.fail(
                "pg_ctl start failed: "
                + result.stdout.decode("utf-8", "replace")
                + "\n"
                + log_text
            )

        url = "postgresql://factpull@127.0.0.1:" + str(port) + "/postgres"

        with psycopg.connect(url, autocommit=True) as conn:
            conn.execute(
                "CREATE TABLE public.accounts (account_id INTEGER PRIMARY KEY, zone_id INTEGER)"
            )
            conn.execute(
                "CREATE TABLE public.zones (zone_id INTEGER PRIMARY KEY, parent_id INTEGER, "
                "main_account INTEGER)"
            )
            conn.execute(
                "ALTER TABLE public.accounts ADD CONSTRAINT fk_zone "
                "FOREIGN KEY (zone_id) REFERENCES public.zones (zone_id)"
            )
            conn.execute(
                "ALTER TABLE public.zones ADD CONSTRAINT fk_parent "
                "FOREIGN KEY (parent_id) REFERENCES public.zones (zone_id)"
            )
            conn.execute(
                "ALTER TABLE public.zones ADD CONSTRAINT fk_main "
                "FOREIGN KEY (main_account) REFERENCES public.accounts (account_id)"
            )
            conn.execute("CREATE TABLE public.mine (x INTEGER)")
            conn.execute("INSERT INTO public.mine (x) VALUES (7)")

            # Two loads in a row.
            for _ in range(2):
                counts = record_loader.load("postgres", "", url, "public", _batches())
                assert dict(counts) == EXPECTED_COUNTS
                assert _rows(conn, ACCOUNTS_SQL) == EXPECTED_ACCOUNTS
                assert _rows(conn, ZONES_SQL) == EXPECTED_ZONES
                assert conn.execute(
                    "SELECT count(*) FROM public.factpull_provenance"
                ).fetchone()[0] == 2
                assert _rows(conn, MINE_SQL) == [(7,)]
                fks = _rows(
                    conn,
                    "SELECT conname, condeferrable FROM pg_constraint WHERE contype = 'f'",
                )
                assert fks, "expected foreign keys in pg_constraint"
                for name, deferrable in fks:
                    assert deferrable is False, name

            before_accounts = _rows(conn, ACCOUNTS_SQL)
            before_zones = _rows(conn, ZONES_SQL)
            before_prov = _rows(conn, PROV_SQL)

            # A broken foreign key (no zone 9) rolls everything back.
            with pytest.raises(record_loader.LoadError):
                record_loader.load(
                    "postgres", "", url, "public", _batches(first_zone_row=["1", "9", "2"])
                )
            assert _rows(conn, ACCOUNTS_SQL) == before_accounts
            assert _rows(conn, ZONES_SQL) == before_zones
            assert _rows(conn, PROV_SQL) == before_prov

            # A foreign key from a table outside the build is refused.
            conn.execute("CREATE SCHEMA notes")
            conn.execute(
                "CREATE TABLE notes.remark (zone_id INTEGER, CONSTRAINT fk_remark "
                "FOREIGN KEY (zone_id) REFERENCES public.zones (zone_id))"
            )
            conn.execute("INSERT INTO notes.remark (zone_id) VALUES (1)")

            with pytest.raises(record_loader.LoadError) as excinfo:
                record_loader.load("postgres", "", url, "public", _batches())
            expected = (
                "table notes.remark refers to public.zones (foreign key fk_remark), "
                "and a build replaces every row of that table; drop the foreign key "
                "and build again."
            )
            message = str(excinfo.value)
            assert "\n" not in message
            assert message == expected
            assert _rows(conn, REMARK_SQL) == [(1,)]
            assert _rows(conn, ACCOUNTS_SQL) == before_accounts
            assert _rows(conn, ZONES_SQL) == before_zones
    finally:
        if started:
            subprocess.run(
                [pg_ctl, "-D", data_dir, "-m", "immediate", "stop"],
                env=env,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
            )
        shutil.rmtree(base, ignore_errors=True)