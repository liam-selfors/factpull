# hotdocs-criterion: sha256:fb5b258afc03770d7ca2227e1cc65eee3361c5487a7a7e923d73b109e8cb0bb3
import importlib.util
import json
import os
import shutil
import socket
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
    for p in Path(build_task.__file__).resolve().parents:
        if p.name == "gen":
            return p.parent
    cwd = Path.cwd().resolve()
    for p in [cwd] + list(cwd.parents):
        if (p / "gen").is_dir():
            return p
    return cwd


def record_loader_path(root):
    base = root / "gen" / "record-loader"
    flat = base / "record_loader.py"
    if flat.is_file():
        return flat
    return base / "record_loader" / "__init__.py"


def record_loader_module(root):
    path = record_loader_path(root)
    assert path.is_file(), "record-loader not found at " + str(path)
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


def write_fake_dmt(tmp_path, dmt_log):
    script = tmp_path / "fake_dmt.py"
    lines = [
        "#!" + sys.executable,
        "import json, os, shutil, sys",
        "LOG = " + repr(str(dmt_log)),
        "REFUSED = " + repr(str(tmp_path / "refused.json")),
        "TEMPLATE = " + repr(str(tmp_path / "template.duckdb")),
        "cmd = sys.argv[1] if len(sys.argv) > 1 else ''",
        "with open(LOG, 'a') as f:",
        "    f.write(cmd + '\\n')",
        "if cmd == 'plan':",
        "    os.makedirs('target', exist_ok=True)",
        "    if os.path.exists(REFUSED):",
        "        shutil.copyfile(REFUSED, os.path.join('target', 'plan.json'))",
        "        os.remove(REFUSED)",
        "        sys.exit(2)",
        "    with open(os.path.join('target', 'plan.json'), 'w') as f:",
        "        f.write(json.dumps(dict(steps=[])))",
        "    sys.exit(0)",
        "if cmd == 'apply':",
        "    if os.path.exists(TEMPLATE) and os.path.exists('profiles.yml'):",
        "        dest = None",
        "        with open('profiles.yml') as f:",
        "            for line in f:",
        "                s = line.strip()",
        "                if s.startswith('path:'):",
        "                    dest = s[len('path:'):].strip().strip(\"'\").strip('\"')",
        "                    break",
        "        if dest:",
        "            shutil.copyfile(TEMPLATE, dest)",
        "    sys.exit(0)",
        "if cmd == 'test':",
        "    print('Tests: 1 passed, 0 failed, 0 errored')",
        "sys.exit(0)",
    ]
    script.write_text("\n".join(lines) + "\n", encoding="utf-8")
    os.chmod(str(script), 0o755)
    return script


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

SHAPE_IDS = ["new_column", "generated_key", "renamed_column", "new_relationship"]


def setup_build(tmp_path, monkeypatch, files, refusals, empty_result):
    root = tool_root()
    w = tmp_path / "w"
    w.mkdir()
    port = free_port()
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
        "duckdb_path = " + json.dumps(str(tmp_path / "factpull.duckdb")) + "\n"
        "postgres_url = " + json.dumps(url) + "\n"
    )
    (w / "factpull.toml").write_text(toml, encoding="utf-8")
    sources = w / "sources"
    if sources.exists():
        shutil.rmtree(str(sources))
    sources.mkdir()
    for name, text in files.items():
        (sources / name).write_bytes(text.encode("utf-8"))

    dmt_log = tmp_path / "dmt.log"
    script = write_fake_dmt(tmp_path, dmt_log)
    monkeypatch.setenv("FACTPULL_DMT", str(script))

    fp = w / ".factpull"
    fp.mkdir(parents=True, exist_ok=True)
    (fp / "build.json").write_text(
        json.dumps({"config_sha256": "0" * 64, "factpull": "unknown", "ledger_sha256": "0" * 64},
                   indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    (tmp_path / "refused.json").write_text(
        json.dumps({"refusals": [refusal(t, c) for t, c in refusals]}), encoding="utf-8"
    )

    empty_log = tmp_path / "empty_tables.log"
    load_log = tmp_path / "load.log"

    def fake_empty_tables(postgres_url, schema, changed, tables, *, repo_root="."):
        with open(str(empty_log), "a", encoding="utf-8") as f:
            f.write(json.dumps({"postgres_url": postgres_url, "schema": schema,
                                "changed": list(changed), "tables": list(tables)}) + "\n")
        if empty_result == "sorted":
            return sorted(changed)
        return []

    def fake_load(target, duckdb_path, postgres_url, schema, batches, *, repo_root="."):
        counts = {}
        for b in batches:
            counts[field(b, "entity")] = len(field(b, "rows"))
        counts["factpull_provenance"] = 0
        with open(str(load_log), "a", encoding="utf-8") as f:
            f.write(json.dumps({"target": target, "schema": schema,
                                "entities": list(counts)}) + "\n")
        return counts

    rl = record_loader_module(root)
    monkeypatch.setattr(rl, "empty_tables", fake_empty_tables)
    monkeypatch.setattr(rl, "load", fake_load)
    return root, w, dmt_log, empty_log, load_log


def read_lines(path):
    if not path.exists():
        return []
    return [line for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


@pytest.mark.parametrize("label,files,refusals,table", SHAPES, ids=SHAPE_IDS)
def test_ac_build_018_replan_after_refusal(tmp_path, monkeypatch, capsys, label, files, refusals, table):
    root, w, dmt_log, empty_log, load_log = setup_build(tmp_path, monkeypatch, files, refusals, "sorted")

    rc = build_task.main(["build", "--workspace", str(w), "--force"], repo_root=str(root))
    out = capsys.readouterr()

    assert rc == 0, out.err
    assert read_lines(dmt_log) == ["compile", "plan", "plan", "apply", "test"]

    calls = [json.loads(line) for line in read_lines(empty_log)]
    assert len(calls) == 1
    assert calls[0]["schema"] == "public"
    assert calls[0]["changed"] == [table]
    assert table in calls[0]["tables"]

    assert len(read_lines(load_log)) == 1

    emptied = "Emptied 1 table(s) to apply the new model: " + table
    assert emptied in out.out
    assert "Build complete" in out.out
    assert out.out.index(emptied) < out.out.index("Build complete")

    assert (w / ".factpull" / "build.json").exists()


def test_ac_build_018_nothing_emptied_prints_no_emptied_line(tmp_path, monkeypatch, capsys):
    label, files, refusals, table = SHAPES[0]
    root, w, dmt_log, empty_log, load_log = setup_build(tmp_path, monkeypatch, files, refusals, "empty")

    rc = build_task.main(["build", "--workspace", str(w), "--force"], repo_root=str(root))
    out = capsys.readouterr()

    assert rc == 0, out.err
    assert "Emptied" not in out.out