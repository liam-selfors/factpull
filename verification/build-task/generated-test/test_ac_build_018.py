# hotdocs-criterion: sha256:0a73ffab677987f6e3bbbd6277cdd8bf8ee57936bedac2c869d1cce3b4a1c69d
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


def _gen_dir():
    return next(p for p in Path(build_task.__file__).resolve().parents if p.name == "gen")


def _record_loader(repo_root):
    base = Path(repo_root) / "gen" / "record-loader"
    flat = base / "record_loader.py"
    path = flat if flat.is_file() else base / "record_loader" / "__init__.py"
    existing = sys.modules.get("record_loader")
    if existing is not None and getattr(existing, "__file__", None):
        if Path(existing.__file__).resolve() == path.resolve():
            return existing
    return load_module(str(path), "record_loader")


def _free_port():
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    return port


def _write_fake_dmt(tmp_path, log_path):
    script = tmp_path / "fake_dmt"
    src = (
        "#!" + sys.executable + "\n"
        "import os, sys, shutil, json\n"
        "LOG = " + repr(str(log_path)) + "\n"
        "REFUSED = " + repr(str(tmp_path / "refused.json")) + "\n"
        "TEMPLATE = " + repr(str(tmp_path / "template.duckdb")) + "\n"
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
    return script


SHAPES = [
    ("new_column_no_blanks", {"t.csv": "id,name,city\n1,a,Oslo\n"}, [("t", "city"), ("t", "name")], "t"),
    ("generated_key_needed", {"t.csv": "id,name\n1,a\n1,b\n"}, [("t", "t_key")], "t"),
    ("renamed_column", {"t.csv": "id,w\n1,abc\n"}, [("t", "w")], "t"),
    (
        "new_relationship",
        {"orders.csv": "order_id,customer_id\n10,1\n", "customers.csv": "customer_id,name\n1,a\n"},
        [("orders", "customer_id")],
        "orders",
    ),
]


def _setup(tmp_path, monkeypatch, files, refusals, empty_result):
    repo_root = str(_gen_dir().parent)
    monkeypatch.chdir(repo_root)

    w = tmp_path / "w"
    (w / "sources").mkdir(parents=True)
    for name, text in files.items():
        (w / "sources" / name).write_text(text)

    url = "postgresql://factpull@127.0.0.1:" + str(_free_port()) + "/factpull"
    toml = (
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
    (w / ".factpull" / "build.json").write_text(
        json.dumps({"config_sha256": "0", "factpull": "0", "ledger_sha256": "0"}) + "\n"
    )

    refused = {
        "refusals": [
            {"code": "E501", "relation_key": "public." + table, "column": column}
            for table, column in refusals
        ]
    }
    (tmp_path / "refused.json").write_text(json.dumps(refused))

    dmt_log = tmp_path / "dmt.log"
    script = _write_fake_dmt(tmp_path, dmt_log)
    monkeypatch.setenv("FACTPULL_DMT", str(script))

    calls_log = tmp_path / "calls.log"
    rl = _record_loader(repo_root)

    def fake_empty_tables(postgres_url, schema, changed, tables, *, repo_root="."):
        with open(calls_log, "a") as f:
            f.write(json.dumps({"call": "empty_tables", "postgres_url": postgres_url, "schema": schema,
                                "changed": list(changed), "tables": list(tables)}) + "\n")
        if empty_result is None:
            return sorted(changed)
        return list(empty_result)

    def fake_load(target, duckdb_path, postgres_url, schema, batches, *, repo_root="."):
        counts = {}
        prov = 0
        names = []
        for b in batches:
            entity = field(b, "entity")
            names.append(entity)
            counts[entity] = len(field(b, "rows"))
            prov += sum(1 for _ in field(b, "provenance"))
        counts["factpull_provenance"] = prov
        with open(calls_log, "a") as f:
            f.write(json.dumps({"call": "load", "target": target, "schema": schema, "entities": names}) + "\n")
        return counts

    monkeypatch.setattr(rl, "empty_tables", fake_empty_tables)
    monkeypatch.setattr(rl, "load", fake_load)

    return repo_root, w, url, dmt_log, calls_log


def _calls(calls_log):
    if not calls_log.exists():
        return []
    return [json.loads(line) for line in calls_log.read_text().splitlines() if line.strip()]


@pytest.mark.parametrize("label,files,refusals,table", SHAPES, ids=[s[0] for s in SHAPES])
def test_refused_plan_empties_and_replans(tmp_path, monkeypatch, capsys, label, files, refusals, table):
    repo_root, w, url, dmt_log, calls_log = _setup(tmp_path, monkeypatch, files, refusals, None)

    rc = build_task.main(["build", "--workspace", str(w), "--force"], repo_root=repo_root)
    out = capsys.readouterr().out

    assert rc == 0, out
    assert dmt_log.read_text().splitlines() == ["compile", "plan", "plan", "apply", "test"]

    calls = _calls(calls_log)
    empties = [c for c in calls if c["call"] == "empty_tables"]
    loads = [c for c in calls if c["call"] == "load"]
    assert len(empties) == 1
    assert empties[0]["schema"] == "public"
    assert empties[0]["changed"] == [table]
    assert table in empties[0]["tables"]
    assert len(loads) == 1
    assert [c["call"] for c in calls] == ["empty_tables", "load"]

    line = "Emptied 1 table(s) to apply the new model: " + table
    assert line in out
    assert "Build complete" in out
    assert out.index(line) < out.index("Build complete")
    assert (w / ".factpull" / "build.json").exists()


def test_empty_tables_returning_nothing_prints_no_emptied(tmp_path, monkeypatch, capsys):
    label, files, refusals, table = SHAPES[0]
    repo_root, w, url, dmt_log, calls_log = _setup(tmp_path, monkeypatch, files, refusals, [])

    rc = build_task.main(["build", "--workspace", str(w), "--force"], repo_root=repo_root)
    out = capsys.readouterr().out

    assert rc == 0, out
    assert "Emptied" not in out