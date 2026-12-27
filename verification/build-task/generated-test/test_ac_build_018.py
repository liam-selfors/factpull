# hotdocs-criterion: sha256:fbf722f20d69b164b5dd5add4783ee9bc559b8033870235bd7d98efa3a0f0c2c
import importlib.util
import json
import os
import socket
import stat
import sys
from pathlib import Path

import pytest

import build_task


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def tool_root():
    gen = next(p for p in Path(build_task.__file__).resolve().parents if p.name == "gen")
    return gen.parent


def record_loader_module(repo_root):
    base = Path(repo_root) / "gen" / "record-loader"
    flat = base / "record_loader.py"
    path = flat if flat.is_file() else base / "record_loader" / "__init__.py"
    existing = sys.modules.get("record_loader")
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and Path(existing_file).resolve() == path.resolve():
            return existing
    return load_module(str(path), "record_loader")


def free_port():
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    return port


def write_fake_dmt(tmp_path):
    log = tmp_path / "dmt.log"
    refused = tmp_path / "refused.json"
    template = tmp_path / "template.duckdb"
    script = tmp_path / "fake_dmt.py"
    src = (
        "#!" + sys.executable + "\n"
        "import os, sys, json, shutil\n"
        "LOG = " + repr(str(log)) + "\n"
        "REFUSED = " + repr(str(refused)) + "\n"
        "TEMPLATE = " + repr(str(template)) + "\n"
        "cmd = sys.argv[1] if len(sys.argv) > 1 else ''\n"
        "with open(LOG, 'a') as f:\n"
        "    f.write(cmd + '\\n')\n"
        "if cmd == 'plan':\n"
        "    os.makedirs('target', exist_ok=True)\n"
        "    if os.path.exists(REFUSED):\n"
        "        shutil.copyfile(REFUSED, os.path.join('target', 'plan.json'))\n"
        "        os.remove(REFUSED)\n"
        "        sys.exit(2)\n"
        "    with open(os.path.join('target', 'plan.json'), 'w') as f:\n"
        "        f.write(json.dumps({'steps': []}))\n"
        "    sys.exit(0)\n"
        "if cmd == 'apply':\n"
        "    if os.path.exists(TEMPLATE) and os.path.exists('profiles.yml'):\n"
        "        dest = None\n"
        "        with open('profiles.yml') as f:\n"
        "            for line in f:\n"
        "                s = line.strip()\n"
        "                if s.startswith('path:'):\n"
        "                    dest = s[len('path:'):].strip().strip('\"').strip(\"'\")\n"
        "        if dest:\n"
        "            shutil.copyfile(TEMPLATE, dest)\n"
        "    sys.exit(0)\n"
        "if cmd == 'test':\n"
        "    print('Tests: 1 passed, 0 failed, 0 errored')\n"
        "    sys.exit(0)\n"
        "sys.exit(0)\n"
    )
    script.write_text(src)
    script.chmod(script.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return script, log, refused


SHAPES = [
    ("new column, no blanks", {"t.csv": "id,name,city\n1,a,Oslo\n"}, [("t", "city"), ("t", "name")], "t"),
    ("generated key needed", {"t.csv": "id,name\n1,a\n1,b\n"}, [("t", "t_key")], "t"),
    ("renamed column", {"t.csv": "id,w\n1,abc\n"}, [("t", "w")], "t"),
    (
        "new relationship",
        {"orders.csv": "order_id,customer_id\n10,1\n", "customers.csv": "customer_id,name\n1,a\n"},
        [("orders", "customer_id")],
        "orders",
    ),
]


def setup_build(tmp_path, monkeypatch, files, refusals, empty_result):
    repo_root = tool_root()
    script, dmt_log, refused = write_fake_dmt(tmp_path)
    monkeypatch.setenv("FACTPULL_DMT", str(script))

    w = tmp_path / "w"
    (w / "sources").mkdir(parents=True)
    for name, text in files.items():
        (w / "sources" / name).write_text(text)
    url = "postgresql://factpull@127.0.0.1:" + str(free_port()) + "/factpull"
    toml = (
        "[sources]\n"
        "paths = [\"sources\"]\n"
        "\n"
        "[model]\n"
        "provider = \"none\"\n"
        "\n"
        "[output]\n"
        "target = \"postgres\"\n"
        "postgres_url = " + json.dumps(url) + "\n"
        "duckdb_path = " + json.dumps(str(tmp_path / "factpull.duckdb")) + "\n"
    )
    (w / "factpull.toml").write_text(toml)
    (w / ".factpull").mkdir()
    build_json = w / ".factpull" / "build.json"
    build_json.write_text(
        json.dumps({"config_sha256": "0" * 64, "factpull": "unknown", "ledger_sha256": "0" * 64}) + "\n"
    )
    refused.write_text(
        json.dumps(
            {
                "refusals": [
                    {"code": "E501", "relation_key": "public." + table, "column": column}
                    for table, column in refusals
                ]
            }
        )
    )

    empty_log = tmp_path / "empty_tables.log"
    load_log = tmp_path / "load.log"

    def fake_empty_tables(postgres_url, schema, changed, tables, *, repo_root="."):
        with open(str(empty_log), "a") as f:
            f.write(json.dumps({"postgres_url": postgres_url, "schema": schema,
                                "changed": list(changed), "tables": list(tables)}) + "\n")
        if empty_result is None:
            return sorted(changed)
        return list(empty_result)

    def fake_load(target, duckdb_path, postgres_url, schema, batches, *, repo_root="."):
        counts = {}
        entities = []
        for b in batches:
            entity = field(b, "entity")
            counts[entity] = len(list(field(b, "rows")))
            entities.append(entity)
        counts["factpull_provenance"] = 0
        with open(str(load_log), "a") as f:
            f.write(json.dumps({"target": target, "schema": schema, "entities": entities}) + "\n")
        return counts

    rl = record_loader_module(repo_root)
    monkeypatch.setattr(rl, "empty_tables", fake_empty_tables)
    monkeypatch.setattr(rl, "load", fake_load)

    return {
        "repo_root": str(repo_root),
        "w": w,
        "build_json": build_json,
        "dmt_log": dmt_log,
        "empty_log": empty_log,
        "load_log": load_log,
    }


def read_lines(path):
    if not path.exists():
        return []
    return [line for line in path.read_text().splitlines() if line.strip()]


@pytest.mark.parametrize("label,files,refusals,table", SHAPES, ids=[s[0] for s in SHAPES])
def test_refused_plan_empties_and_replans(tmp_path, monkeypatch, capsys, label, files, refusals, table):
    env = setup_build(tmp_path, monkeypatch, files, refusals, None)

    code = build_task.main(["build", "--workspace", str(env["w"]), "--force"], repo_root=env["repo_root"])
    out = capsys.readouterr().out

    assert code == 0, out
    assert read_lines(env["dmt_log"]) == ["compile", "plan", "plan", "apply", "test"]

    calls = [json.loads(line) for line in read_lines(env["empty_log"])]
    assert len(calls) == 1
    assert calls[0]["schema"] == "public"
    assert calls[0]["changed"] == [table]
    assert table in calls[0]["tables"]

    assert len(read_lines(env["load_log"])) == 1

    emptied = "Emptied 1 table(s) to apply the new model: " + table
    assert emptied in out
    assert "Build complete" in out
    assert out.index(emptied) < out.index("Build complete")

    assert env["build_json"].exists()


def test_refused_plan_nothing_emptied_prints_no_emptied(tmp_path, monkeypatch, capsys):
    label, files, refusals, table = SHAPES[0]
    env = setup_build(tmp_path, monkeypatch, files, refusals, [])

    code = build_task.main(["build", "--workspace", str(env["w"]), "--force"], repo_root=env["repo_root"])
    out = capsys.readouterr().out

    assert code == 0, out
    assert "Emptied" not in out