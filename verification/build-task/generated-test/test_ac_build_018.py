# hotdocs-criterion: sha256:c08c05926d44885593fe6d120e660c0dadcd089c5324a91c81994375fdb753ad
"""AC-BUILD-018: for postgres, an E501 refusal on the model's own tables makes
main empty those tables, plan once more, and go on (R-BUILD-007, step 7r)."""

import importlib.util
import json
import os
import socket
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


def _tool_root():
    gen = next(p for p in Path(build_task.__file__).resolve().parents if p.name == "gen")
    return gen.parent


def _record_loader(repo_root):
    base = Path(repo_root) / "gen" / "record-loader"
    flat = base / "record_loader.py"
    path = flat if flat.is_file() else base / "record_loader" / "__init__.py"
    existing = sys.modules.get("record_loader")
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and Path(existing_file).resolve() == path.resolve():
            return existing
    return load_module(str(path), "record_loader")


def _free_port():
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    return port


def _write_fake_dmt(tmp_path):
    script = tmp_path / "fake_dmt.py"
    log = tmp_path / "dmt.log"
    refused = tmp_path / "refused.json"
    template = tmp_path / "template.duckdb"
    src = (
        "#!" + sys.executable + "\n"
        "import os, sys, json, shutil\n"
        "LOG = " + repr(str(log)) + "\n"
        "REFUSED = " + repr(str(refused)) + "\n"
        "TEMPLATE = " + repr(str(template)) + "\n"
        "cmd = sys.argv[1] if len(sys.argv) > 1 else ''\n"
        "with open(LOG, 'a') as f:\n"
        "    f.write(cmd + '\\n')\n"
        "if cmd == 'apply':\n"
        "    if os.path.exists(TEMPLATE) and os.path.exists('profiles.yml'):\n"
        "        dest = None\n"
        "        with open('profiles.yml') as f:\n"
        "            for line in f:\n"
        "                s = line.strip()\n"
        "                if s.startswith('path:'):\n"
        "                    dest = s[5:].strip().strip(\"'\").strip('\"')\n"
        "        if dest:\n"
        "            shutil.copyfile(TEMPLATE, dest)\n"
        "    sys.exit(0)\n"
        "if cmd == 'plan':\n"
        "    os.makedirs('target', exist_ok=True)\n"
        "    if os.path.exists(REFUSED):\n"
        "        shutil.copyfile(REFUSED, os.path.join('target', 'plan.json'))\n"
        "        os.remove(REFUSED)\n"
        "        sys.exit(2)\n"
        "    with open(os.path.join('target', 'plan.json'), 'w') as f:\n"
        "        f.write(json.dumps({'steps': []}))\n"
        "    sys.exit(0)\n"
        "if cmd == 'test':\n"
        "    print('Tests: 1 passed, 0 failed, 0 errored')\n"
        "    sys.exit(0)\n"
        "sys.exit(0)\n"
    )
    script.write_text(src)
    os.chmod(str(script), 0o755)
    return script, log, refused


def _make_workspace(tmp_path, files):
    w = tmp_path / "w"
    (w / "sources").mkdir(parents=True)
    for name, text in files.items():
        (w / "sources" / name).write_text(text)
    url = "postgresql://factpull@127.0.0.1:" + str(_free_port()) + "/factpull"
    toml = (
        "[sources]\n"
        "paths = [\"sources\"]\n"
        "\n"
        "[model]\n"
        "provider = \"none\"\n"
        "\n"
        "[output]\n"
        "target = \"postgres\"\n"
        "duckdb_path = " + json.dumps(str(tmp_path / "factpull.duckdb")) + "\n"
        "postgres_url = " + json.dumps(url) + "\n"
    )
    (w / "factpull.toml").write_text(toml)
    (w / ".factpull").mkdir()
    build_json = w / ".factpull" / "build.json"
    build_json.write_text(json.dumps({
        "config_sha256": "0" * 64,
        "factpull": "0",
        "ledger_sha256": "0" * 64,
    }, indent=2, sort_keys=True) + "\n")
    return w, url, build_json


def _refusal(table, column):
    return {"code": "E501", "relation_key": "public." + table, "column": column}


def _install_stubs(monkeypatch, repo_root, calls_log, empty_result):
    rl = _record_loader(repo_root)

    def empty_tables(postgres_url, schema, changed, tables, *, repo_root="."):
        changed = list(changed)
        tables = list(tables)
        with open(calls_log, "a") as f:
            f.write(json.dumps({"fn": "empty_tables", "postgres_url": postgres_url,
                                "schema": schema, "changed": changed,
                                "tables": tables}) + "\n")
        return empty_result(changed)

    def load(target, duckdb_path, postgres_url, schema, batches, *, repo_root="."):
        batches = list(batches)
        counts = {}
        for b in batches:
            counts[field(b, "entity")] = len(list(field(b, "rows")))
        counts["factpull_provenance"] = 0
        with open(calls_log, "a") as f:
            f.write(json.dumps({"fn": "load", "target": target, "schema": schema,
                                "entities": [field(b, "entity") for b in batches]}) + "\n")
        return counts

    monkeypatch.setattr(rl, "empty_tables", empty_tables)
    monkeypatch.setattr(rl, "load", load)


def _read_calls(calls_log):
    if not os.path.exists(calls_log):
        return []
    with open(calls_log) as f:
        return [json.loads(line) for line in f if line.strip()]


SHAPES = [
    ("new column, no blanks",
     {"t.csv": "id,name,city\n1,a,Oslo\n"},
     [("t", "city"), ("t", "name")], "t"),
    ("generated key needed",
     {"t.csv": "id,name\n1,a\n1,b\n"},
     [("t", "t_key")], "t"),
    ("renamed column",
     {"t.csv": "id,w\n1,abc\n"},
     [("t", "w")], "t"),
    ("new relationship",
     {"orders.csv": "order_id,customer_id\n10,1\n",
      "customers.csv": "customer_id,name\n1,a\n"},
     [("orders", "customer_id")], "orders"),
]


def _run(tmp_path, monkeypatch, capsys, files, refusals, empty_result):
    repo_root = str(_tool_root())
    script, dmt_log, refused = _write_fake_dmt(tmp_path)
    monkeypatch.setenv("FACTPULL_DMT", str(script))
    w, url, build_json = _make_workspace(tmp_path, files)
    refused.write_text(json.dumps({"refusals": [_refusal(t, c) for t, c in refusals]}))
    calls_log = str(tmp_path / "calls.log")
    _install_stubs(monkeypatch, repo_root, calls_log, empty_result)
    monkeypatch.chdir(str(tmp_path))
    code = build_task.main(["build", "--workspace", str(w), "--force"], repo_root=repo_root)
    out, err = capsys.readouterr()
    return code, out, err, dmt_log, calls_log, build_json, url


@pytest.mark.parametrize("label,files,refusals,table", SHAPES, ids=[s[0] for s in SHAPES])
def test_refused_plan_empties_and_replans(tmp_path, monkeypatch, capsys, label, files, refusals, table):
    code, out, err, dmt_log, calls_log, build_json, url = _run(
        tmp_path, monkeypatch, capsys, files, refusals, lambda changed: sorted(changed))

    assert code == 0, "stdout:\n" + out + "\nstderr:\n" + err

    log_lines = [l for l in dmt_log.read_text().splitlines() if l.strip()]
    assert log_lines == ["compile", "plan", "plan", "apply", "test"]

    calls = _read_calls(calls_log)
    assert [c["fn"] for c in calls] == ["empty_tables", "load"]
    empty = calls[0]
    assert empty["schema"] == "public"
    assert empty["changed"] == [table]
    assert table in empty["tables"]

    lines = out.splitlines()
    emptied = "Emptied 1 table(s) to apply the new model: " + table
    assert emptied in lines, out
    assert "Build complete" in lines, out
    assert lines.index(emptied) < lines.index("Build complete")

    assert build_json.exists()


def test_nothing_emptied_prints_no_emptied_line(tmp_path, monkeypatch, capsys):
    label, files, refusals, table = SHAPES[0]
    code, out, err, dmt_log, calls_log, build_json, url = _run(
        tmp_path, monkeypatch, capsys, files, refusals, lambda changed: [])

    assert code == 0, "stdout:\n" + out + "\nstderr:\n" + err
    assert "Emptied" not in out