# hotdocs-criterion: sha256:92bca79eff8260754d583f61d65467a8ce5de0ce5a6c3ccf7a07eeb8463b849d
import glob
import os
import shutil
import socket
import subprocess
import sys
import tempfile
from pathlib import Path

import build_task


def _repo_root():
    for p in Path(build_task.__file__).resolve().parents:
        if p.name == "gen":
            return str(p.parent)
    return "."


def _find_pg_bin(name):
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


def _write(path, text):
    with open(path, "w", encoding="utf-8", newline="") as f:
        f.write(text)


def test_cs_model_005_postgres_rebuild_empties_and_refills(tmp_path, monkeypatch, capsys):
    import psycopg

    dmt = os.path.join(os.path.dirname(sys.executable), "dmt")
    assert os.path.isfile(dmt), "real dmt command not found at " + dmt
    monkeypatch.setenv("FACTPULL_DMT", dmt)
    monkeypatch.delenv("FACTPULL_PG_PASSWORD", raising=False)

    initdb = _find_pg_bin("initdb")
    pg_ctl = _find_pg_bin("pg_ctl")
    assert initdb is not None, "initdb not found (PATH or /usr/lib/postgresql/*/bin/)"
    assert pg_ctl is not None, "pg_ctl not found (PATH or /usr/lib/postgresql/*/bin/)"

    pg_env = dict(os.environ)
    pg_env["LC_ALL"] = "C"

    base = tempfile.mkdtemp(dir="/tmp")
    data_dir = os.path.join(base, "data")
    log_file = os.path.join(base, "server.log")
    port = _free_port()
    try:
        r = subprocess.run(
            [initdb, "-D", data_dir, "-U", "factpull", "-A", "trust", "-E", "UTF8", "--no-sync"],
            env=pg_env, capture_output=True, text=True, timeout=300,
        )
        assert r.returncode == 0, "initdb failed: " + r.stdout + r.stderr

        options = "-h 127.0.0.1 -p " + str(port) + " -k " + base + " -F"
        r = subprocess.run(
            [pg_ctl, "-w", "-D", data_dir, "-l", log_file, "-o", options, "start"],
            env=pg_env, capture_output=True, text=True, timeout=300,
        )
        if r.returncode != 0:
            log_text = ""
            if os.path.exists(log_file):
                with open(log_file, encoding="utf-8", errors="replace") as f:
                    log_text = f.read()
            raise AssertionError("pg_ctl start failed: " + r.stdout + r.stderr + log_text)

        conninfo = "host=127.0.0.1 port=" + str(port) + " user=factpull dbname=postgres"

        def query(sql):
            with psycopg.connect(conninfo, autocommit=True) as conn:
                with conn.cursor() as cur:
                    cur.execute(sql)
                    if cur.description is None:
                        return None
                    return [tuple(row) for row in cur.fetchall()]

        ws = tmp_path / "ws"
        (ws / "sources").mkdir(parents=True)
        url = "postgresql://factpull@127.0.0.1:" + str(port) + "/postgres"
        _write(
            ws / "factpull.toml",
            "[model]\n"
            "provider = \"none\"\n"
            "\n"
            "[output]\n"
            "target = \"postgres\"\n"
            "postgres_url = " + '"' + url + '"' + "\n",
        )
        _write(ws / "sources" / "accounts.csv", "account_id,zone_id\n1,5\n2,6\n")
        zones_csv = ws / "sources" / "zones.csv"
        _write(zones_csv, "zone_id,label\n5,abc\n6,def\n")

        monkeypatch.chdir(ws)
        repo_root = _repo_root()

        def build(*extra):
            capsys.readouterr()
            code = build_task.main(["build", "--workspace", str(ws), *extra], repo_root=repo_root)
            out, err = capsys.readouterr()
            return code, out, err

        # First build, own table, forced rebuild
        code, out, err = build()
        assert code == 0, "first build failed:\n" + out + "\n" + err
        assert "Emptied" not in out

        query("create table public.mine (x integer)")
        query("insert into public.mine values (7)")

        code, out, err = build("--force")
        assert code == 0, "forced build failed:\n" + out + "\n" + err
        assert "Emptied" not in out

        assert query("select count(*) from public.accounts") == [(2,)]
        assert query("select zone_id, label from public.zones order by zone_id") == [(5, "abc"), (6, "def")]
        assert query("select count(*) from public.factpull_provenance") == [(8,)]

        # Label becomes a number: tables emptied, then refilled
        _write(zones_csv, "zone_id,label\n5,10\n6,20\n")
        code, out, err = build()
        assert code == 0, "second build failed:\n" + out + "\n" + err
        emptied = [line for line in out.splitlines() if line.startswith("Emptied 2 table(s) ")]
        assert emptied, "no 'Emptied 2 table(s) ' line in:\n" + out
        assert "accounts" in emptied[0] and "zones" in emptied[0], emptied[0]
        assert query("select zone_id, label from public.zones order by zone_id") == [(5, 10), (6, 20)]
        assert query("select count(*) from public.accounts") == [(2,)]
        assert query("select x from public.mine") == [(7,)]

        # A view on zones blocks the change
        query("create view public.v as select label from public.zones")
        _write(zones_csv, "zone_id,label\n5,abc\n6,def\n")
        code, out, err = build()
        assert code == 1, "third build should fail:\n" + out + "\n" + err
        err_lines = [line for line in err.splitlines() if line.strip()]
        assert err_lines, "no stderr from third build"
        assert err_lines[-1] == "factpull: the tables are empty until the next successful build", err
        assert query("select count(*) from public.zones") == [(0,)]

        # Drop the view: the build succeeds again
        query("drop view public.v")
        code, out, err = build()
        assert code == 0, "fourth build failed:\n" + out + "\n" + err
        assert query("select zone_id, label from public.zones order by zone_id") == [(5, "abc"), (6, "def")]
        assert query("select x from public.mine") == [(7,)]
    finally:
        try:
            if os.path.isdir(data_dir):
                subprocess.run(
                    [pg_ctl, "-D", data_dir, "-m", "immediate", "stop"],
                    env=pg_env, capture_output=True, text=True, timeout=120,
                )
        finally:
            shutil.rmtree(base, ignore_errors=True)