# hotdocs-criterion: sha256:b249342222a894c5bcddd87c0be7b96e63e88baeef7e5601eb26630f85aff66c
import json
import os
import socket
import stat
import sys

import pytest

import build_task


SHAPES = [
    (
        "new column, no blanks",
        {"t.csv": "id,name,city\n1,a,Oslo\n"},
        [("t", "city"), ("t", "name")],
        "t",
    ),
    (
        "generated key needed",
        {"t.csv": "id,name\n1,a\n1,b\n"},
        [("t", "t_key")],
        "t",
    ),
    (
        "renamed column",
        {"t.csv": "id,w\n1,abc\n"},
        [("t", "w")],
        "t",
    ),
    (
        "new relationship",
        {
            "orders.csv": "order_id,customer_id\n10,1\n",
            "customers.csv": "customer_id,name\n1,a\n",
        },
        [("orders", "customer_id")],
        "orders",
    ),
]


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def free_port():
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    return port


def refusal(table, column):
    return {"code": "E501", "relation_key": "public." + table, "column": column}


def write_fake_dmt(tmp_path, dmt_log):
    script = tmp_path / "fake_dmt"
    refused = str(tmp_path / "refused.json")
    template = str(tmp_path / "template.duckdb")
    src = (
        "#!" + sys.executable + "\n"
        "import json\n"
        "import os\n"
        "import shutil\n"
        "import sys\n"
        "LOG = " + repr(str(dmt_log)) + "\n"
        "REFUSED = " + repr(refused) + "\n"
        "TEMPLATE = " + repr(template) + "\n"
        "cmd = sys.argv[1] if len(sys.argv) > 1 else ''\n"
        "with open(LOG, 'a', encoding='utf-8') as fh:\n"
        "    fh.write(cmd + '\\n')\n"
        "if cmd == 'plan':\n"
        "    os.makedirs('target', exist_ok=True)\n"
        "    if os.path.exists(REFUSED):\n"
        "        shutil.copyfile(REFUSED, os.path.join('target', 'plan.json'))\n"
        "        os.remove(REFUSED)\n"
        "        sys.exit(2)\n"
        "    with open(os.path.join('target', 'plan.json'), 'w', encoding='utf-8') as fh:\n"
        "        fh.write(json.dumps({'steps': []}))\n"
        "    sys.exit(0)\n"
        "if cmd == 'apply' and os.path.exists(TEMPLATE) and os.path.exists('profiles.yml'):\n"
        "    target_path = None\n"
        "    with open('profiles.yml', encoding='utf-8') as fh:\n"
        "        for line in fh:\n"
        "            s = line.strip()\n"
        "            if s.startswith('path:'):\n"
        "                target_path = s[len('path:'):].strip().strip(\"'\").strip('\"')\n"
        "    if target_path:\n"
        "        shutil.copyfile(TEMPLATE, target_path)\n"
        "if cmd == 'test':\n"
        "    print('Tests: 1 passed, 0 failed, 0 errored')\n"
        "sys.exit(0)\n"
    )
    script.write_text(src, encoding="utf-8")
    script.chmod(script.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return script


def write_fake_record_loader(repo_root, calls_log, build_json, mode):
    d = repo_root / "gen" / "record-loader"
    d.mkdir(parents=True)
    src = (
        "import dataclasses\n"
        "import datetime\n"
        "import decimal\n"
        "import json\n"
        "import os\n"
        "from typing import Iterable\n"
        "\n"
        "PROVENANCE_TABLE = 'factpull_provenance'\n"
        "CALLS = " + repr(str(calls_log)) + "\n"
        "BUILD_JSON = " + repr(str(build_json)) + "\n"
        "MODE = " + repr(mode) + "\n"
        "\n"
        "\n"
        "class LoadError(Exception):\n"
        "    pass\n"
        "\n"
        "\n"
        "@dataclasses.dataclass(eq=True, slots=True)\n"
        "class ProvenanceRow:\n"
        "    entity: str\n"
        "    entity_key: str\n"
        "    field: str\n"
        "    source_id: str\n"
        "    location: str\n"
        "    quote: str\n"
        "    confidence: float\n"
        "\n"
        "\n"
        "@dataclasses.dataclass(eq=True)\n"
        "class RowBatch:\n"
        "    entity: str\n"
        "    columns: list\n"
        "    types: list\n"
        "    rows: list\n"
        "    provenance: Iterable\n"
        "\n"
        "\n"
        "def _log(rec):\n"
        "    with open(CALLS, 'a', encoding='utf-8') as fh:\n"
        "        fh.write(json.dumps(rec) + '\\n')\n"
        "\n"
        "\n"
        "def convert(text, logical_type):\n"
        "    if text is None:\n"
        "        return None\n"
        "    base = logical_type.split('(')[0]\n"
        "    try:\n"
        "        if base == 'boolean':\n"
        "            low = text.lower()\n"
        "            if low in ('true', 'yes'):\n"
        "                return True\n"
        "            if low in ('false', 'no'):\n"
        "                return False\n"
        "            raise ValueError(text)\n"
        "        if base in ('smallint', 'integer', 'bigint'):\n"
        "            return int(text)\n"
        "        if base == 'decimal':\n"
        "            return decimal.Decimal(text)\n"
        "        if base in ('float32', 'float64'):\n"
        "            return float(text)\n"
        "        if base == 'date':\n"
        "            return datetime.date.fromisoformat(text)\n"
        "        if base in ('timestamp', 'timestamp_tz'):\n"
        "            t = text\n"
        "            if t.endswith('Z'):\n"
        "                t = t[:-1] + '+00:00'\n"
        "            if len(t) > 10 and t[10] == ' ':\n"
        "                t = t[:10] + 'T' + t[11:]\n"
        "            return datetime.datetime.fromisoformat(t)\n"
        "    except (ValueError, decimal.InvalidOperation):\n"
        "        raise LoadError('cannot convert ' + repr(text) + ' to ' + logical_type)\n"
        "    return text\n"
        "\n"
        "\n"
        "def load(target, duckdb_path, postgres_url, schema, batches, *, repo_root='.'):\n"
        "    counts = {}\n"
        "    prov = 0\n"
        "    entities = []\n"
        "    for b in batches:\n"
        "        counts[b.entity] = len(b.rows)\n"
        "        entities.append(b.entity)\n"
        "        prov += sum(1 for _ in b.provenance)\n"
        "    counts[PROVENANCE_TABLE] = prov\n"
        "    _log({'fn': 'load', 'target': target, 'postgres_url': postgres_url,\n"
        "          'schema': schema, 'entities': entities})\n"
        "    return counts\n"
        "\n"
        "\n"
        "def empty_tables(postgres_url, schema, changed, tables, *, repo_root='.'):\n"
        "    _log({'fn': 'empty_tables', 'postgres_url': postgres_url, 'schema': schema,\n"
        "          'changed': list(changed), 'tables': list(tables),\n"
        "          'build_json_exists': os.path.exists(BUILD_JSON)})\n"
        "    if MODE == 'none':\n"
        "        return []\n"
        "    return sorted(changed)\n"
        "\n"
        "\n"
        "def carry_audit(previous_path, next_path, *, repo_root='.'):\n"
        "    return 0\n"
    )
    (d / "record_loader.py").write_text(src, encoding="utf-8")


def setup_build(tmp_path, monkeypatch, files, refusals, mode):
    ws = tmp_path / "w"
    sources = ws / "sources"
    sources.mkdir(parents=True)
    for name, text in files.items():
        (sources / name).write_text(text, encoding="utf-8")

    port = free_port()
    url = "postgresql://factpull@127.0.0.1:" + str(port) + "/factpull"
    toml = (
        "[model]\n"
        "provider = \"none\"\n"
        "\n"
        "[output]\n"
        "target = \"postgres\"\n"
        "postgres_url = " + json.dumps(url) + "\n"
        "duckdb_path = " + json.dumps(str(tmp_path / "factpull.duckdb")) + "\n"
    )
    (ws / "factpull.toml").write_text(toml, encoding="utf-8")

    fp_dir = ws / ".factpull"
    fp_dir.mkdir()
    build_json = fp_dir / "build.json"
    build_json.write_text(
        json.dumps(
            {"config_sha256": "0" * 64, "factpull": "unknown", "ledger_sha256": "0" * 64},
            indent=2,
            sort_keys=True,
        )
        + "\n",
        encoding="utf-8",
    )

    (tmp_path / "refused.json").write_text(
        json.dumps({"refusals": [refusal(t, c) for t, c in refusals]}), encoding="utf-8"
    )

    dmt_log = tmp_path / "dmt.log"
    script = write_fake_dmt(tmp_path, dmt_log)
    monkeypatch.setenv("FACTPULL_DMT", str(script))

    repo_root = tmp_path / "repo"
    calls_log = tmp_path / "calls.log"
    write_fake_record_loader(repo_root, calls_log, build_json, mode)

    return {
        "ws": ws,
        "url": url,
        "build_json": build_json,
        "dmt_log": dmt_log,
        "calls_log": calls_log,
        "repo_root": repo_root,
    }


def read_calls(path):
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def read_dmt_log(path):
    if not path.exists():
        return []
    return [line for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


@pytest.mark.parametrize(
    "label,files,refusals,table", SHAPES, ids=[s[0] for s in SHAPES]
)
def test_e501_refusal_empties_and_replans(tmp_path, monkeypatch, capsys, label, files, refusals, table):
    env = setup_build(tmp_path, monkeypatch, files, refusals, "sorted")

    code = build_task.main(
        ["build", "--workspace", str(env["ws"]), "--force"], repo_root=str(env["repo_root"])
    )
    out = capsys.readouterr().out

    assert code == 0, out
    assert read_dmt_log(env["dmt_log"]) == ["compile", "plan", "plan", "apply", "test"]

    calls = read_calls(env["calls_log"])
    empties = [c for c in calls if c["fn"] == "empty_tables"]
    loads = [c for c in calls if c["fn"] == "load"]
    assert len(empties) == 1
    e = empties[0]
    assert e["schema"] == "public"
    assert e["changed"] == [table]
    assert table in e["tables"]
    assert e["build_json_exists"] is False
    assert len(loads) == 1
    names = [c["fn"] for c in calls]
    assert names.index("empty_tables") < names.index("load")

    emptied = "Emptied 1 table(s) to apply the new model: " + table
    assert emptied in out
    assert "Build complete" in out
    assert out.index(emptied) < out.index("Build complete")

    assert env["build_json"].exists()


def test_e501_refusal_nothing_emptied_prints_no_line(tmp_path, monkeypatch, capsys):
    label, files, refusals, table = SHAPES[0]
    env = setup_build(tmp_path, monkeypatch, files, refusals, "none")

    code = build_task.main(
        ["build", "--workspace", str(env["ws"]), "--force"], repo_root=str(env["repo_root"])
    )
    out = capsys.readouterr().out

    assert code == 0, out
    assert "Emptied" not in out