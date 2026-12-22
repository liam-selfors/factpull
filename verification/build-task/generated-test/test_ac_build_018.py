# hotdocs-criterion: sha256:62ca671d2431a8a9a93b9880adb677db37d0cd6c4a9932f4e57419b55fd8c468
import importlib.util
import json
import os
import shutil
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


def _tool_root():
    for p in Path(build_task.__file__).resolve().parents:
        if p.name == "gen":
            return p.parent
    return Path.cwd().resolve()


def _dep_path(root, slug):
    module_name = slug.replace("-", "_")
    base = Path(root) / "gen" / slug
    flat = base / (module_name + ".py")
    if flat.is_file():
        return flat
    return base / module_name / "__init__.py"


def _record_loader(root):
    path = _dep_path(root, "record-loader")
    existing = sys.modules.get("record_loader")
    if existing is not None and getattr(existing, "__file__", None):
        try:
            if Path(existing.__file__).resolve() == path.resolve():
                return existing
        except OSError:
            pass
    return load_module(str(path), "record_loader")


def _free_port():
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    return port


def _write_fake_dmt(tmp_path, log_path):
    script = tmp_path / "fake_dmt.py"
    refused = tmp_path / "refused.json"
    template = tmp_path / "template.duckdb"
    src = (
        "#!" + sys.executable + "\n"
        "import os\n"
        "import shutil\n"
        "import sys\n"
        "LOG = " + repr(str(log_path)) + "\n"
        "REFUSED = " + repr(str(refused)) + "\n"
        "TEMPLATE = " + repr(str(template)) + "\n"
        "cmd = sys.argv[1] if len(sys.argv) > 1 else ''\n"
        "with open(LOG, 'a', encoding='utf-8') as f:\n"
        "    f.write(cmd + '\\n')\n"
        "if cmd == 'plan':\n"
        "    os.makedirs('target', exist_ok=True)\n"
        "    if os.path.exists(REFUSED):\n"
        "        shutil.copyfile(REFUSED, os.path.join('target', 'plan.json'))\n"
        "        os.remove(REFUSED)\n"
        "        sys.exit(2)\n"
        "    with open(os.path.join('target', 'plan.json'), 'w', encoding='utf-8') as f:\n"
        "        f.write('{\"steps\": []}')\n"
        "    sys.exit(0)\n"
        "if cmd == 'apply':\n"
        "    if os.path.exists(TEMPLATE) and os.path.exists('profiles.yml'):\n"
        "        target_path = None\n"
        "        with open('profiles.yml', encoding='utf-8') as f:\n"
        "            for line in f:\n"
        "                s = line.strip()\n"
        "                if s.startswith('path:'):\n"
        "                    target_path = s[len('path:'):].strip().strip(\"'\").strip('\"')\n"
        "        if target_path:\n"
        "            shutil.copyfile(TEMPLATE, target_path)\n"
        "    sys.exit(0)\n"
        "if cmd == 'test':\n"
        "    print('Tests: 1 passed, 0 failed, 0 errored')\n"
        "    sys.exit(0)\n"
        "sys.exit(0)\n"
    )
    script.write_text(src, encoding="utf-8")
    script.chmod(script.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return script


def _setup(tmp_path, monkeypatch, empty_returns_changed):
    root = _tool_root()
    w = tmp_path / "w"
    w.mkdir()
    port = _free_port()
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
    (w / "factpull.toml").write_text(toml, encoding="utf-8")

    dmt_log = tmp_path / "dmt.log"
    calls_log = tmp_path / "calls.log"
    script = _write_fake_dmt(tmp_path, dmt_log)
    monkeypatch.setenv("FACTPULL_DMT", str(script))

    rl = _record_loader(root)

    def empty_tables(postgres_url, schema, changed, tables, *, repo_root="."):
        with open(calls_log, "a", encoding="utf-8") as f:
            f.write(json.dumps({"call": "empty_tables", "postgres_url": postgres_url,
                                "schema": schema, "changed": list(changed),
                                "tables": list(tables)}) + "\n")
        return sorted(changed) if empty_returns_changed else []

    def load(target, duckdb_path, postgres_url, schema, batches, *, repo_root="."):
        counts = {}
        prov = 0
        for b in batches:
            counts[field(b, "entity")] = len(field(b, "rows"))
            for _ in field(b, "provenance"):
                prov += 1
        counts["factpull_provenance"] = prov
        with open(calls_log, "a", encoding="utf-8") as f:
            f.write(json.dumps({"call": "load", "target": target, "schema": schema}) + "\n")
        return counts

    monkeypatch.setattr(rl, "empty_tables", empty_tables)
    monkeypatch.setattr(rl, "load", load)
    return root, w, url, dmt_log, calls_log


def _refusal(table, column):
    return {"code": "E501", "relation_key": "public." + table, "column": column}


SHAPES = [
    ("new column, no blanks", {"t.csv": "id,name,city\n1,a,Oslo\n"},
     [("t", "city"), ("t", "name")], "t"),
    ("generated key needed", {"t.csv": "id,name\n1,a\n1,b\n"},
     [("t", "t_key")], "t"),
    ("renamed column", {"t.csv": "id,w\n1,abc\n"},
     [("t", "w")], "t"),
    ("new relationship", {"orders.csv": "order_id,customer_id\n10,1\n",
                          "customers.csv": "customer_id,name\n1,a\n"},
     [("orders", "customer_id")], "orders"),
]


def _run_shape(tmp_path, root, w, dmt_log, calls_log, files, refusals, capsys):
    sources = w / "sources"
    if sources.exists():
        shutil.rmtree(sources)
    sources.mkdir()
    for name, text in files.items():
        (sources / name).write_text(text, encoding="utf-8")
    fp = w / ".factpull"
    fp.mkdir(exist_ok=True)
    (fp / "build.json").write_text(
        json.dumps({"config_sha256": "0" * 64, "factpull": "unknown",
                    "ledger_sha256": "0" * 64}, indent=2, sort_keys=True) + "\n",
        encoding="utf-8")
    (tmp_path / "refused.json").write_text(
        json.dumps({"refusals": [_refusal(t, c) for t, c in refusals]}), encoding="utf-8")
    for p in (dmt_log, calls_log):
        if p.exists():
            p.unlink()
    capsys.readouterr()
    code = build_task.main(["build", "--workspace", str(w), "--force"], repo_root=str(root))
    out = capsys.readouterr().out
    dmt_lines = dmt_log.read_text(encoding="utf-8").split() if dmt_log.exists() else []
    calls = []
    if calls_log.exists():
        calls = [json.loads(l) for l in calls_log.read_text(encoding="utf-8").splitlines() if l.strip()]
    return code, out, dmt_lines, calls


def test_ac_build_018_refused_plan_empties_and_replans(tmp_path, monkeypatch, capsys):
    root, w, url, dmt_log, calls_log = _setup(tmp_path, monkeypatch, True)
    for label, files, refusals, table in SHAPES:
        code, out, dmt_lines, calls = _run_shape(
            tmp_path, root, w, dmt_log, calls_log, files, refusals, capsys)
        assert code == 0, (label, out)
        assert dmt_lines == ["compile", "plan", "plan", "apply", "test"], (label, dmt_lines)
        assert [c["call"] for c in calls] == ["empty_tables", "load"], (label, calls)
        et = calls[0]
        assert et["schema"] == "public", label
        assert et["changed"] == [table], (label, et)
        assert table in et["tables"], (label, et)
        line = "Emptied 1 table(s) to apply the new model: " + table
        assert line in out, (label, out)
        assert "Build complete" in out, (label, out)
        assert out.index(line) < out.index("Build complete"), (label, out)
        assert (w / ".factpull" / "build.json").exists(), label


def test_ac_build_018_empty_tables_returns_nothing(tmp_path, monkeypatch, capsys):
    root, w, url, dmt_log, calls_log = _setup(tmp_path, monkeypatch, False)
    label, files, refusals, table = SHAPES[0]
    code, out, dmt_lines, calls = _run_shape(
        tmp_path, root, w, dmt_log, calls_log, files, refusals, capsys)
    assert code == 0, out
    assert "Emptied" not in out, out