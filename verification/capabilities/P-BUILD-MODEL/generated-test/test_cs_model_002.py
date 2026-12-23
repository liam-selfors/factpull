# hotdocs-criterion: sha256:b8f1050dc3ba34bc13d7fa79bf53b105fc754c31b9f5d6f8198a2dab71d798d2
"""CS-MODEL-002: after "factpull build" from customers.csv holding 3 rows,
"factpull query 'select count(*) from customers'" prints 3."""

import os
import stat
import sys
from pathlib import Path

import build_task
import factpull_cli
import query_task  # noqa: F401  (component imports as given)


def _tool_root():
    gen = next(p for p in Path(build_task.__file__).resolve().parents if p.name == "gen")
    return str(gen.parent)


def _real_dmt():
    path = os.path.join(os.path.dirname(sys.executable), "dmt")
    if os.path.isfile(path) and os.access(path, os.X_OK):
        return path
    return None


def _make_template(tmp_path):
    # Used only with the fake dmt: stands in for the tables a real
    # "dmt apply" would create in the next database.
    import duckdb

    template = tmp_path / "template.duckdb"
    con = duckdb.connect(str(template))
    try:
        con.execute(
            'CREATE TABLE main."customers" ("customer_id" VARCHAR, "name" VARCHAR, "email" VARCHAR)'
        )
    finally:
        con.close()
    return template


def _write_fake_dmt(tmp_path):
    log = tmp_path / "dmt.log"
    template = tmp_path / "template.duckdb"
    script = tmp_path / "dmt"
    src = (
        "#!" + sys.executable + "\n"
        "import os, shutil, sys\n"
        "LOG = " + repr(str(log)) + "\n"
        "TEMPLATE = " + repr(str(template)) + "\n"
        "arg = sys.argv[1] if len(sys.argv) > 1 else ''\n"
        "with open(LOG, 'a', encoding='utf-8') as f:\n"
        "    f.write(arg + '\\n')\n"
        "if arg == 'apply' and os.path.exists(TEMPLATE):\n"
        "    target = None\n"
        "    with open('profiles.yml', encoding='utf-8') as f:\n"
        "        for line in f:\n"
        "            s = line.strip()\n"
        "            if s.startswith('path:'):\n"
        "                v = s[len('path:'):].strip()\n"
        "                if len(v) >= 2 and v[0] == v[-1] and v[0] in ('\"', \"'\"):\n"
        "                    v = v[1:-1]\n"
        "                target = v\n"
        "                break\n"
        "    if target:\n"
        "        shutil.copyfile(TEMPLATE, target)\n"
        "if arg == 'plan':\n"
        "    os.makedirs('target', exist_ok=True)\n"
        "    with open(os.path.join('target', 'plan.json'), 'w', encoding='utf-8') as f:\n"
        "        f.write('{\"steps\": []}')\n"
        "if arg == 'test':\n"
        "    print('Tests: 1 passed, 0 failed, 0 errored')\n"
        "sys.exit(0)\n"
    )
    script.write_text(src, encoding="utf-8")
    script.chmod(script.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return script


def test_cs_model_002_query_counts_built_rows(tmp_path, monkeypatch, capsys):
    root = _tool_root()

    ws = tmp_path / "ws"
    (ws / "sources").mkdir(parents=True)
    (ws / "factpull.toml").write_text(
        "[model]\n"
        "provider = \"none\"\n"
        "\n"
        "[output]\n"
        "target = \"duckdb\"\n"
        "duckdb_path = \"factpull.duckdb\"\n",
        encoding="utf-8",
    )
    (ws / "sources" / "customers.csv").write_text(
        "customer_id,name,email\n"
        "1,Ann,ann@example.com\n"
        "2,Bob,bob@example.com\n"
        "3,Cy,cy@example.com\n",
        encoding="utf-8",
    )

    dmt = _real_dmt()
    if dmt is None:
        _make_template(tmp_path)
        dmt = str(_write_fake_dmt(tmp_path))
    monkeypatch.setenv("FACTPULL_DMT", dmt)
    monkeypatch.chdir(ws)

    code = factpull_cli.main(["build"], tool_root=root)
    out = capsys.readouterr()
    assert code == 0, "build failed:\nstdout:\n" + out.out + "\nstderr:\n" + out.err
    assert (ws / "factpull.duckdb").exists()

    code = factpull_cli.main(["query", "select count(*) from customers"], tool_root=root)
    out = capsys.readouterr()
    assert code == 0, "query failed:\nstdout:\n" + out.out + "\nstderr:\n" + out.err

    lines = [line for line in out.out.split("\n") if line != ""]
    assert lines, "query printed nothing"
    # With the header, the first line names the column and the row follows.
    assert lines[-1] == "3", out.out
    assert len(lines) == 2, out.out