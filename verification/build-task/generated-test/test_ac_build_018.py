# hotdocs-criterion: sha256:335e2e49aa009c8bf74a75fe4ac3d3e37829ee2d3a955a4fa20259f0732df448
import importlib.util
import json
import os
import socket
import stat
import sys
from pathlib import Path

import pytest

import build_task


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def tool_root():
    gen = next(p for p in Path(build_task.__file__).resolve().parents if p.name == "gen")
    return gen.parent


def record_loader_module(repo_root):
    base = Path(repo_root) / "gen" / "record-loader"
    flat = base / "record_loader.py"
    path = flat if flat.is_file() else base / "record_loader" / "__init__.py"
    existing = sys.modules.get("record_loader")
    if existing is not None and getattr(existing, "__file__", None):
        if os.path.realpath(existing.__file__) == os.path.realpath(str(path)):
            return existing
    return load_module(str(path), "record_loader")


def free_port():
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    return port


def write_fake_dmt(tmp_path):
    log = str(tmp_path / "dmt.log")
    refused = str(tmp_path / "refused.json")
    template = str(tmp_path / "template.duckdb")
    script = tmp_path / "fake_dmt.py"
    src = (
        "#!" + sys.executable + "\n"
        "import os, sys, shutil, json\n"
        "LOG = " + repr(log) + "\n"
        "REFUSED = " + repr(refused) + "\n"
        "TEMPLATE = " + repr(template) + "\n"
        "cmd = sys.argv[1] if len(sys.argv) > 1 else ''\n"
        "with open(LOG, 'a', encoding='utf-8') as f:\n"
        "    f.write(cmd + '\\n')\n"
        "if cmd == 'apply':\n"
        "    if os.path.exists(TEMPLATE) and os.path.exists('profiles.yml'):\n"
        "        dest = None\n"
        "        with open('profiles.yml', encoding='utf-8') as f:\n"
        "            for line in f:\n"
        "                s = line.strip()\n"
        "                if s.startswith('path:'):\n"
        "                    dest = s[len('path:'):].strip().strip(\"'\").strip('\"')\n"
        "        if dest:\n"
        "            shutil.copyfile(TEMPLATE, dest)\n"
        "    sys.exit(0)\n"
        "if cmd == 'plan':\n"
        "    os.makedirs('target', exist_ok=True)\n"
        "    if os.path.exists(REFUSED):\n"
        "        shutil.copyfile(REFUSED, os.path.join('target', 'plan.json'))\n"
        "        os.remove(REFUSED)\n"
        "        sys.exit(2)\n"
        "    with open(os.path.join('target', 'plan.json'), 'w', encoding='utf-8') as f:\n"
        "        f.write(json.dumps({'steps': []}))\n"
        "    sys.exit(0)\n"
        "if cmd == 'test':\n"
        "    print('Tests: 1 passed, 0 failed, 0 errored')\n"
        "    sys.exit(0)\n"
        "sys.exit(0)\n"
    )
    script.write_text(src, encoding="utf-8")
    script.chmod(script.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return str(script), log


def refusal(table, column):
    return {"code": "E501", "relation_key": "public." + table, "column": column}


SHAPES = [
    ("new column, no blanks", {"t.csv": "id,name,city\n1,a,Oslo\n"},
     [("t", "city"), ("t", "name")], "t"),
    ("generated key needed", {"t.csv": "id,name\n1,a\n1,b\n"},
     [("t", "t_key")], "t"),
    ("renamed column", {"t.csv": "id,w\n1,abc\n"},
     [("t", "w")], "t"),
    ("new relationship",
     {"orders.csv": "order_id,customer_id\n10,1\n", "customers.csv": "customer_id,name\n1,a\n"},
     [("orders", "customer_id")], "orders"),
]


def setup_build(tmp_path, monkeypatch, files, refusals, empty_result):
    repo_root = str(tool_root())
    w = tmp_path / "w"
    (w / "sources").mkdir(parents=True)
    for name, text in files.items():
        (w / "sources" / name).write_text(text, encoding="utf-8")
    port = free_port()
    url = "postgresql://factpull@127.0.0.1:" + str(port) + "/factpull"
    toml = (
        "[model]\n"
        "provider = \"none\"\n"
        "\n"
        "[output]\n"
        "target = \"postgres\"\n"
        "duckdb_path = " + json.dumps(str(tmp_path / "factpull.duckdb")) + "\n"
        "postgres_url = " + json.dumps(url) + "\n"
    )
    (w / "factpull.toml").write_text(toml, encoding="utf-8")
    (w / ".factpull").mkdir()
    (w / ".factpull" / "build.json").write_text(
        json.dumps({"config_sha256": "0" * 64, "factpull": "unknown", "ledger_sha256": "0" * 64},
                   indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    (tmp_path / "refused.json").write_text(
        json.dumps({"refusals": [refusal(t, c) for t, c in refusals]}), encoding="utf-8"
    )
    dmt, log = write_fake_dmt(tmp_path)
    monkeypatch.setenv("FACTPULL_DMT", dmt)

    rl = record_loader_module(repo_root)
    empty_calls = []
    load_calls = []

    def fake_empty_tables(postgres_url, schema, changed, tables, *, repo_root="."):
        empty_calls.append({"postgres_url": postgres_url, "schema": schema,
                            "changed": list(changed), "tables": list(tables)})
        return sorted(changed) if empty_result is None else list(empty_result)

    def fake_load(target, duckdb_path, postgres_url, schema, batches, *, repo_root="."):
        load_calls.append({"target": target, "schema": schema})
        counts = {}
        for b in batches:
            counts[field(b, "entity")] = len(field(b, "rows"))
        counts["factpull_provenance"] = 0
        return counts

    monkeypatch.setattr(rl, "empty_tables", fake_empty_tables)
    monkeypatch.setattr(rl, "load", fake_load)
    return repo_root, w, url, log, empty_calls, load_calls


@pytest.mark.parametrize("label,files,refusals,table", SHAPES, ids=[s[0] for s in SHAPES])
def test_refused_plan_empties_and_replans(tmp_path, monkeypatch, capsys, label, files, refusals, table):
    repo_root, w, url, log, empty_calls, load_calls = setup_build(
        tmp_path, monkeypatch, files, refusals, None
    )
    rc = build_task.main(["build", "--workspace", str(w), "--force"], repo_root=repo_root)
    out = capsys.readouterr().out
    assert rc == 0, out
    with open(log, encoding="utf-8") as f:
        assert [line.strip() for line in f if line.strip()] == ["compile", "plan", "plan", "apply", "test"]
    assert len(empty_calls) == 1
    call = empty_calls[0]
    assert call["schema"] == "public"
    assert call["changed"] == [table]
    assert table in call["tables"]
    assert len(load_calls) == 1
    line = "Emptied 1 table(s) to apply the new model: " + table
    assert line in out
    assert "Build complete" in out
    assert out.index(line) < out.index("Build complete")
    assert (w / ".factpull" / "build.json").exists()


def test_nothing_emptied_prints_no_emptied_line(tmp_path, monkeypatch, capsys):
    label, files, refusals, table = SHAPES[0]
    repo_root, w, url, log, empty_calls, load_calls = setup_build(
        tmp_path, monkeypatch, files, refusals, []
    )
    rc = build_task.main(["build", "--workspace", str(w), "--force"], repo_root=repo_root)
    out = capsys.readouterr().out
    assert rc == 0, out
    assert "Emptied" not in out