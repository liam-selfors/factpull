"""Measure the history prototype against D8's budgets.

    python measure.py churn <work dir with run-1, run-2, run-3 workspaces>
    python measure.py record <workspace> <history file> <build id> <timestamp>
    python measure.py queries <history file> <current database>

`churn` treats three independent extraction runs of the same sources as
three successive builds, with and without damping. `record` appends one
build of a workspace and prints the rows written and the seconds taken.
`queries` times the as-of and changes helpers, the integrity checks, and
a query on the current tables.
"""
import json
import os
import sys
import tempfile
import time

import duckdb

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import history as H  # noqa: E402


def churn(work):
    for damp in (True, False):
        path = os.path.join(tempfile.mkdtemp(), "h.duckdb")
        rows = []
        for i, (run, ts) in enumerate([("run-1", "2026-01-01"), ("run-1", "2026-01-02"),
                                       ("run-2", "2026-01-03"), ("run-3", "2026-01-04")], 1):
            ws = os.path.join(work, run)
            r = H.record(os.path.join(ws, "factpull.duckdb"), path,
                         os.path.join(ws, "model", "models", "factpull.yml"), i, ts, damp=damp)
            rows.append({"run": run, "versions": r["inserted"], "tombstones": r["closed"], "seconds": r["seconds"]})
        print(json.dumps({"damped": damp, "builds": rows}))


def record(ws, path, build_id, ts):
    r = H.record(os.path.join(ws, "factpull.duckdb"), path, os.path.join(ws, "model", "models", "factpull.yml"),
                 int(build_id), ts)
    print(json.dumps(r))


def timed(con, sql):
    t = time.perf_counter()
    r = con.execute(sql).fetchall()
    return round(time.perf_counter() - t, 4), r[:3]


def queries(path, current):
    h = duckdb.connect(path, read_only=True)
    biggest = h.execute("SELECT entity FROM key_map GROUP BY 1 ORDER BY count(*) DESC LIMIT 1").fetchone()[0]
    ts = h.execute("SELECT max(built_at) FROM build_log").fetchone()[0]
    print(biggest, "as_of", timed(h, f'SELECT count(*) FROM "{biggest}_as_of"(TIMESTAMP \'{ts}\')'))
    print(biggest, "changes", timed(h, f'SELECT count(*) FROM "{biggest}_changes"(TIMESTAMP \'2000-01-01\', TIMESTAMP \'{ts}\')'))
    h.close()
    print("checks", H.checks(path))
    c = duckdb.connect(current, read_only=True)
    print("current", biggest, timed(c, f'SELECT count(*) FROM main."{biggest}"'))


if __name__ == "__main__":
    {"churn": churn, "record": record, "queries": queries}[sys.argv[1]](*sys.argv[2:])
