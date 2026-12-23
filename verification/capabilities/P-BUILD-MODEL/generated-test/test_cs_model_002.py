# hotdocs-criterion: sha256:acbbd3575fb8b9cb7fa61a7d36af99e9f2146a161eb5be300c5a5d5ab5cbcde5
"""CS-MODEL-002: after "factpull build" over customers.csv with 3 rows,
"factpull query 'select count(*) from customers'" prints 3."""

import os
import stat
import sys

import duckdb

import build_task
import factpull_cli
import query_task


def _write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)


def _real_dmt():
    candidate = os.path.join(os.path.dirname(sys.executable), "dmt")
    if os.path.isfile(candidate) and os.access(candidate, os.X_OK):
        return candidate
    return None


def _make_fake_dmt(tmp_path):
    log_path = str(tmp_path / "dmt.log")
    template = str(tmp_path / "template.duckdb")

    # Template database: the tables a real "dmt apply" would create.
    con = duckdb.connect(template)
    try:
        con.execute(
            'CREATE TABLE main."customers" ('
            '"customers_key" VARCHAR, "customer_id" VARCHAR, '
            '"name" VARCHAR, "email" VARCHAR)'
        )
    finally:
        con.close()

    script = (
        "#!" + sys.executable + "\n"
        "import os\n"
        "import re\n"
        "import shutil\n"
        "import sys\n"
        "LOG = " + repr(log_path) + "\n"
        "TEMPLATE = " + repr(template) + "\n"
        "arg = sys.argv[1] if len(sys.argv) > 1 else ''\n"
        "with open(LOG, 'a', encoding='utf-8') as f:\n"
        "    f.write(arg + '\\n')\n"
        "if arg == 'apply' and os.path.exists(TEMPLATE):\n"
        "    target = None\n"
        "    with open('profiles.yml', encoding='utf-8') as f:\n"
        "        for line in f:\n"
        "            m = re.match(r'^\\s*path:\\s*(.+?)\\s*$', line)\n"
        "            if m:\n"
        "                target = m.group(1).strip().strip('\\'\"')\n"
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
    fake = tmp_path / "dmt"
    fake.write_text(script, encoding="utf-8")
    fake.chmod(fake.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return str(fake)


def test_query_counts_built_rows(tmp_path, monkeypatch, capsys):
    ws = tmp_path / "ws"
    ws.mkdir()
    db_path = str(ws / "factpull.duckdb")
    _write(
        str(ws / "factpull.toml"),
        "[model]\n"
        "provider = \"none\"\n"
        "\n"
        "[output]\n"
        "target = \"duckdb\"\n"
        "duckdb_path = " + repr(db_path).replace("'", '"') + "\n",
    )
    _write(
        str(ws / "sources" / "customers.csv"),
        "customer_id,name,email\n"
        "1,Ann,ann@example.com\n"
        "2,Bob,bob@example.com\n"
        "3,Cy,cy@example.com\n",
    )

    dmt = _real_dmt() or _make_fake_dmt(tmp_path)
    monkeypatch.setenv("FACTPULL_DMT", dmt)
    monkeypatch.chdir(ws)

    code = factpull_cli.main(["build"])
    out = capsys.readouterr()
    assert code == 0, "build failed:\n" + out.out + "\n" + out.err
    assert os.path.isfile(db_path)

    code = factpull_cli.main(["query", "select count(*) from customers"])
    out = capsys.readouterr()
    assert code == 0, "query failed:\n" + out.out + "\n" + out.err
    lines = [line for line in out.out.splitlines() if line.strip() != ""]
    assert lines, "query printed nothing"
    assert lines[-1].strip() == "3", out.out