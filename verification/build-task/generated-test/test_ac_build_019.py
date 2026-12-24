# hotdocs-criterion: sha256:05b37950f998bf8aa29a83d761772a2f94df1358af6f3c657d4dafc397ce0045
import json
import os
import socket
import stat
import sys

import pytest

import build_task


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def free_port():
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    return port


def fake_loader_source(log_path, mode_path):
    return (
        "import dataclasses\n"
        "import json\n"
        "import os\n"
        "from typing import Iterable\n"
        "\n"
        "LOG = " + repr(log_path) + "\n"
        "MODE = " + repr(mode_path) + "\n"
        "PROVENANCE_TABLE = 'factpull_provenance'\n"
        "\n"
        "\n"
        "class LoadError(Exception):\n"
        "    pass\n"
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
        "def _log(rec):\n"
        "    with open(LOG, 'a', encoding='utf-8') as f:\n"
        "        f.write(json.dumps(rec) + '\\n')\n"
        "\n"
        "\n"
        "def convert(text, logical_type):\n"
        "    return text\n"
        "\n"
        "\n"
        "def load(target, duckdb_path, postgres_url, schema, batches, *, repo_root='.'):\n"
        "    _log({'fn': 'load', 'target': target, 'schema': schema})\n"
        "    out = {}\n"
        "    for b in batches:\n"
        "        out[b.entity] = len(b.rows)\n"
        "    out[PROVENANCE_TABLE] = 0\n"
        "    return out\n"
        "\n"
        "\n"
        "def empty_tables(postgres_url, schema, changed, tables, *, repo_root='.'):\n"
        "    _log({'fn': 'empty_tables', 'schema': schema, 'changed': list(changed), 'tables': list(tables)})\n"
        "    if os.path.exists(MODE):\n"
        "        with open(MODE, encoding='utf-8') as f:\n"
        "            if f.read().strip() == 'raise':\n"
        "                raise LoadError('boom')\n"
        "    return sorted(set(changed))\n"
        "\n"
        "\n"
        "def carry_audit(previous_path, next_path, *, repo_root='.'):\n"
        "    _log({'fn': 'carry_audit'})\n"
        "    return 0\n"
    )


def fake_dmt_source(log_path, refused_path, mode_path, template_path):
    return (
        "#!" + sys.executable + "\n"
        "import json\n"
        "import os\n"
        "import shutil\n"
        "import sys\n"
        "\n"
        "LOG = " + repr(log_path) + "\n"
        "REFUSED = " + repr(refused_path) + "\n"
        "MODE = " + repr(mode_path) + "\n"
        "TEMPLATE = " + repr(template_path) + "\n"
        "cmd = sys.argv[1] if len(sys.argv) > 1 else ''\n"
        "with open(LOG, 'a', encoding='utf-8') as f:\n"
        "    f.write(cmd + '\\n')\n"
        "mode = {}\n"
        "if os.path.exists(MODE):\n"
        "    with open(MODE, encoding='utf-8') as f:\n"
        "        mode = json.load(f)\n"
        "if cmd == 'plan':\n"
        "    os.makedirs('target', exist_ok=True)\n"
        "    if os.path.exists(REFUSED):\n"
        "        shutil.copyfile(REFUSED, os.path.join('target', 'plan.json'))\n"
        "        if not mode.get('keep'):\n"
        "            os.remove(REFUSED)\n"
        "        sys.exit(mode.get('plan_exit', 2))\n"
        "    with open(os.path.join('target', 'plan.json'), 'w', encoding='utf-8') as f:\n"
        "        f.write(json.dumps({'steps': []}))\n"
        "    sys.exit(0)\n"
        "if cmd == 'apply' and os.path.exists(TEMPLATE) and os.path.exists('profiles.yml'):\n"
        "    with open('profiles.yml', encoding='utf-8') as f:\n"
        "        for line in f:\n"
        "            s = line.strip()\n"
        "            if s.startswith('path:'):\n"
        "                p = s[len('path:'):].strip().strip(\"'\").strip('\"')\n"
        "                shutil.copyfile(TEMPLATE, p)\n"
        "                break\n"
        "if cmd == 'test':\n"
        "    print('Tests: 1 passed, 0 failed, 0 errored')\n"
        "sys.exit(0)\n"
    )


class Env:
    pass


def write_config(env, target):
    text = (
        "[sources]\n"
        "paths = [\"sources\"]\n"
        "\n"
        "[model]\n"
        "provider = \"none\"\n"
        "\n"
        "[output]\n"
        "target = " + json.dumps(target) + "\n"
        "duckdb_path = " + json.dumps(env.duckdb_path) + "\n"
        "postgres_url = " + json.dumps(env.postgres_url) + "\n"
    )
    with open(os.path.join(env.w, "factpull.toml"), "w", encoding="utf-8") as f:
        f.write(text)


@pytest.fixture
def env(tmp_path, monkeypatch):
    e = Env()
    e.tmp = str(tmp_path)
    e.w = str(tmp_path / "w")
    os.makedirs(os.path.join(e.w, "sources"))
    with open(os.path.join(e.w, "sources", "t.csv"), "w", encoding="utf-8", newline="") as f:
        f.write("id,name,city\n1,a,Oslo\n")
    e.duckdb_path = str(tmp_path / "w" / "factpull.duckdb")
    e.postgres_url = "postgresql://factpull@127.0.0.1:" + str(free_port()) + "/factpull"
    write_config(e, "postgres")

    e.repo_root = str(tmp_path / "repo")
    e.loader_log = str(tmp_path / "loader_log.jsonl")
    e.loader_mode = str(tmp_path / "loader_mode.txt")
    os.makedirs(os.path.join(e.repo_root, "gen", "record-loader"))
    with open(os.path.join(e.repo_root, "gen", "record-loader", "record_loader.py"), "w", encoding="utf-8") as f:
        f.write(fake_loader_source(e.loader_log, e.loader_mode))

    e.dmt_log = str(tmp_path / "dmt_log.txt")
    e.refused = str(tmp_path / "refused.json")
    e.dmt_mode = str(tmp_path / "dmt_mode.json")
    e.template = str(tmp_path / "template.duckdb")
    dmt = str(tmp_path / "fake_dmt")
    with open(dmt, "w", encoding="utf-8") as f:
        f.write(fake_dmt_source(e.dmt_log, e.refused, e.dmt_mode, e.template))
    os.chmod(dmt, os.stat(dmt).st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    monkeypatch.setenv("FACTPULL_DMT", dmt)
    e.build_json = os.path.join(e.w, ".factpull", "build.json")
    return e


def prepare(env, refused, plan_exit=2, keep=False, loader_mode=""):
    for p in (env.dmt_log, env.loader_log):
        if os.path.exists(p):
            os.remove(p)
    with open(env.refused, "w", encoding="utf-8") as f:
        f.write(json.dumps(refused))
    with open(env.dmt_mode, "w", encoding="utf-8") as f:
        f.write(json.dumps({"plan_exit": plan_exit, "keep": keep}))
    with open(env.loader_mode, "w", encoding="utf-8") as f:
        f.write(loader_mode)
    os.makedirs(os.path.dirname(env.build_json), exist_ok=True)
    with open(env.build_json, "w", encoding="utf-8") as f:
        f.write(json.dumps({"config_sha256": "0" * 64, "factpull": "x", "ledger_sha256": "0" * 64}, indent=2, sort_keys=True) + "\n")


def run(env, capsys):
    capsys.readouterr()
    code = build_task.main(["build", "--workspace", env.w, "--force"], repo_root=env.repo_root)
    out = capsys.readouterr()
    return code, out.out, out.err


def dmt_log(env):
    if not os.path.exists(env.dmt_log):
        return []
    with open(env.dmt_log, encoding="utf-8") as f:
        return [line.strip() for line in f if line.strip()]


def loader_calls(env, fn):
    if not os.path.exists(env.loader_log):
        return []
    with open(env.loader_log, encoding="utf-8") as f:
        recs = [json.loads(line) for line in f if line.strip()]
    return [r for r in recs if r["fn"] == fn]


def refusal(table, column, code="E501", relation_key=None):
    return {
        "code": code,
        "relation_key": relation_key if relation_key is not None else "public." + table,
        "column": column,
        "message": "column " + column + " of " + table + " cannot change with rows present",
    }


OTHER_FAILURES = [
    {"refusals": [refusal("notes", "x")]},
    {"refusals": [refusal("t", "city", code="E999")]},
    {"refusals": [refusal("t", "city", relation_key="other.t")]},
    {"refusals": []},
    {"steps": []},
]


@pytest.mark.parametrize("refused", OTHER_FAILURES)
def test_other_failed_plan_empties_nothing(env, capsys, refused):
    prepare(env, refused)
    code, out, err = run(env, capsys)
    assert code == 1
    assert loader_calls(env, "empty_tables") == []
    assert loader_calls(env, "load") == []
    assert dmt_log(env) == ["compile", "plan"]
    assert "Emptied" not in out
    assert "factpull: dmt plan failed (exit 2)" in err
    assert "the tables are empty" not in err


def test_plan_exit_1_empties_nothing(env, capsys):
    prepare(env, {"refusals": [refusal("t", "city")]}, plan_exit=1)
    code, out, err = run(env, capsys)
    assert code == 1
    assert loader_calls(env, "empty_tables") == []


def test_refuses_every_plan_never_plans_third_time(env, capsys):
    prepare(env, {"refusals": [refusal("t", "city")]}, keep=True)
    code, out, err = run(env, capsys)
    assert code == 1
    assert dmt_log(env) == ["compile", "plan", "plan"]
    calls = loader_calls(env, "empty_tables")
    assert len(calls) == 1
    assert calls[0]["schema"] == "public"
    assert calls[0]["changed"] == ["t"]
    assert "t" in calls[0]["tables"]
    lines = [line for line in err.splitlines() if line.strip()]
    assert lines
    assert lines[-1] == "factpull: the tables are empty until the next successful build"
    assert not os.path.exists(env.build_json)


def test_empty_tables_load_error(env, capsys):
    prepare(env, {"refusals": [refusal("t", "city")]}, loader_mode="raise")
    code, out, err = run(env, capsys)
    assert code == 1
    assert dmt_log(env) == ["compile", "plan"]
    assert "factpull: load failed: boom" in err
    assert not os.path.exists(env.build_json)


def test_duckdb_target_does_not_replan(env, capsys):
    write_config(env, "duckdb")
    prepare(env, {"refusals": [refusal("t", "city")]})
    code, out, err = run(env, capsys)
    assert code == 1
    assert dmt_log(env) == ["compile", "plan"]
    assert loader_calls(env, "empty_tables") == []