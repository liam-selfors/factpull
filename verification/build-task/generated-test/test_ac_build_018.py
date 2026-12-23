# hotdocs-criterion: sha256:840e87f73bb4e7ddabbbecdb4acf144493c73db3df17a963d243d76fa098ebc7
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


def _record_loader():
    name = "record_loader"
    local = Path(os.getcwd()) / "gen" / "record-loader"
    if local.is_dir():
        base = local
    else:
        gen = next(p for p in Path(build_task.__file__).resolve().parents if p.name == "gen")
        base = gen / "record-loader"
    if (base / "record_loader.py").is_file():
        path = base / "record_loader.py"
    else:
        path = base / "record_loader" / "__init__.py"
    existing = sys.modules.get(name)
    existing_file = getattr(existing, "__file__", None) if existing is not None else None
    if existing_file and Path(existing_file).resolve() == path.resolve():
        return existing
    return load_module(str(path), name)


def _free_port():
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    return port


def _write_fake_dmt(tmp_path):
    log = str(tmp_path / "dmt.log")
    refused = str(tmp_path / "refused.json")
    template = str(tmp_path / "template.duckdb")
    src = (
        "#!" + sys.executable + "\n"
        "import os\n"
        "import shutil\n"
        "import sys\n"
        "LOG = " + repr(log) + "\n"
        "REFUSED = " + repr(refused) + "\n"
        "TEMPLATE = " + repr(template) + "\n"
        "cmd = sys.argv[1] if len(sys.argv) > 1 else ''\n"
        "with open(LOG, 'a') as f:\n"
        "    f.write(cmd + '\\n')\n"
        "if cmd == 'apply':\n"
        "    if os.path.exists(TEMPLATE) and os.path.exists('profiles.yml'):\n"
        "        with open('profiles.yml') as pf:\n"
        "            for line in pf:\n"
        "                s = line.strip()\n"
        "                if s.startswith('path:'):\n"
        "                    p = s[5:].strip().strip('\\'\"')\n"
        "                    shutil.copyfile(TEMPLATE, p)\n"
        "                    break\n"
        "    sys.exit(0)\n"
        "if cmd == 'plan':\n"
        "    os.makedirs('target', exist_ok=True)\n"
        "    if os.path.exists(REFUSED):\n"
        "        shutil.copyfile(REFUSED, os.path.join('target', 'plan.json'))\n"
        "        os.remove(REFUSED)\n"
        "        sys.exit(2)\n"
        "    with open(os.path.join('target', 'plan.json'), 'w') as f:\n"
        "        f.write('{\"steps\": []}')\n"
        "    sys.exit(0)\n"
        "if cmd == 'test':\n"
        "    print('Tests: 1 passed, 0 failed, 0 errored')\n"
        "sys.exit(0)\n"
    )
    script = tmp_path / "fake_dmt"
    script.write_text(src, encoding="utf-8")
    script.chmod(script.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return script, log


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


def _setup(tmp_path, monkeypatch, files, refusals, empty_returns_changed):
    w = tmp_path / "w"
    (w / "sources").mkdir(parents=True)
    for name, text in files.items():
        (w / "sources" / name).write_text(text, encoding="utf-8")
    port = _free_port()
    url = "postgresql://factpull@127.0.0.1:" + str(port) + "/factpull"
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
    (w / "factpull.toml").write_text(toml, encoding="utf-8")
    (w / ".factpull").mkdir()
    (w / ".factpull" / "build.json").write_text(
        json.dumps({"config_sha256": "0", "factpull": "0", "ledger_sha256": "0"}, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    refused = {
        "refusals": [
            {"code": "E501", "relation_key": "public." + table, "column": column}
            for table, column in refusals
        ]
    }
    (tmp_path / "refused.json").write_text(json.dumps(refused), encoding="utf-8")

    script, dmt_log = _write_fake_dmt(tmp_path)
    monkeypatch.setenv("FACTPULL_DMT", str(script))

    calls_log = str(tmp_path / "calls.log")

    def empty_tables(postgres_url, schema, changed, tables, *, repo_root="."):
        with open(calls_log, "a", encoding="utf-8") as f:
            f.write(json.dumps({"call": "empty_tables", "postgres_url": postgres_url, "schema": schema,
                                "changed": list(changed), "tables": list(tables)}) + "\n")
        return sorted(changed) if empty_returns_changed else []

    def load(target, duckdb_path, postgres_url, schema, batches, *, repo_root="."):
        result = {}
        for batch in batches:
            result[field(batch, "entity")] = len(field(batch, "rows"))
        result["factpull_provenance"] = 0
        with open(calls_log, "a", encoding="utf-8") as f:
            f.write(json.dumps({"call": "load", "target": target, "schema": schema}) + "\n")
        return result

    rl = _record_loader()
    monkeypatch.setattr(rl, "empty_tables", empty_tables)
    monkeypatch.setattr(rl, "load", load)
    return w, dmt_log, calls_log


def _read_lines(path):
    if not os.path.exists(path):
        return []
    with open(path, encoding="utf-8") as f:
        return [line.rstrip("\n") for line in f if line.strip()]


@pytest.mark.parametrize("label,files,refusals,table", SHAPES, ids=[s[0] for s in SHAPES])
def test_refused_plan_empties_and_replans(tmp_path, monkeypatch, capsys, label, files, refusals, table):
    w, dmt_log, calls_log = _setup(tmp_path, monkeypatch, files, refusals, True)

    code = build_task.main(["build", "--workspace", str(w), "--force"])
    out, err = capsys.readouterr()

    assert code == 0, (out, err)
    assert _read_lines(dmt_log) == ["compile", "plan", "plan", "apply", "test"]

    calls = [json.loads(line) for line in _read_lines(calls_log)]
    assert [c["call"] for c in calls] == ["empty_tables", "load"], calls
    et = calls[0]
    assert et["schema"] == "public"
    assert et["changed"] == [table]
    assert table in et["tables"]

    lines = out.splitlines()
    emptied = "Emptied 1 table(s) to apply the new model: " + table
    assert emptied in lines, out
    assert "Build complete" in lines, out
    assert lines.index(emptied) < lines.index("Build complete")

    assert (w / ".factpull" / "build.json").exists()


def test_refused_plan_nothing_emptied_prints_no_emptied(tmp_path, monkeypatch, capsys):
    label, files, refusals, table = SHAPES[0]
    w, dmt_log, calls_log = _setup(tmp_path, monkeypatch, files, refusals, False)

    code = build_task.main(["build", "--workspace", str(w), "--force"])
    out, err = capsys.readouterr()

    assert code == 0, (out, err)
    assert "Emptied" not in out