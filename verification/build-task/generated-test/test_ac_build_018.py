# hotdocs-criterion: sha256:4f23d68384fc822f08e1287a95a7970c03bc1f7fdc1d29d5a1b83810f4447239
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
    path = path.resolve()
    existing = sys.modules.get("record_loader")
    if existing is not None and getattr(existing, "__file__", None):
        try:
            if Path(existing.__file__).resolve() == path:
                return existing
        except OSError:
            pass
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
    lines = [
        "#!" + sys.executable,
        "import os",
        "import shutil",
        "import sys",
        "LOG = " + repr(str(log)),
        "REFUSED = " + repr(str(refused)),
        "TEMPLATE = " + repr(str(template)),
        "cmd = sys.argv[1] if len(sys.argv) > 1 else ''",
        "with open(LOG, 'a', encoding='utf-8') as f:",
        "    f.write(cmd + '\\n')",
        "if cmd == 'plan':",
        "    os.makedirs('target', exist_ok=True)",
        "    if os.path.exists(REFUSED):",
        "        shutil.copyfile(REFUSED, os.path.join('target', 'plan.json'))",
        "        os.remove(REFUSED)",
        "        sys.exit(2)",
        "    with open(os.path.join('target', 'plan.json'), 'w', encoding='utf-8') as f:",
        "        f.write(" + repr('{"steps": []}') + ")",
        "    sys.exit(0)",
        "if cmd == 'apply':",
        "    if os.path.exists(TEMPLATE) and os.path.exists('profiles.yml'):",
        "        with open('profiles.yml', encoding='utf-8') as f:",
        "            for line in f:",
        "                s = line.strip()",
        "                if s.startswith('path:'):",
        "                    p = s[len('path:'):].strip().strip(chr(34)).strip(chr(39))",
        "                    if p:",
        "                        shutil.copyfile(TEMPLATE, p)",
        "                    break",
        "    sys.exit(0)",
        "if cmd == 'test':",
        "    print('Tests: 1 passed, 0 failed, 0 errored')",
        "    sys.exit(0)",
        "sys.exit(0)",
    ]
    script = tmp_path / "fake_dmt.py"
    script.write_text("\n".join(lines) + "\n", encoding="utf-8")
    script.chmod(script.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return script, log, refused


def make_workspace(tmp_path, files):
    w = tmp_path / "ws"
    (w / "sources").mkdir(parents=True)
    for name, text in files.items():
        (w / "sources" / name).write_bytes(text.encode("utf-8"))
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
        "duckdb_path = " + json.dumps(str(tmp_path / "factpull.duckdb")) + "\n"
        "postgres_url = " + json.dumps(url) + "\n"
    )
    (w / "factpull.toml").write_text(toml, encoding="utf-8")
    (w / ".factpull").mkdir()
    (w / ".factpull" / "build.json").write_text(
        json.dumps({"config_sha256": "0" * 64, "factpull": "unknown", "ledger_sha256": "0" * 64}) + "\n",
        encoding="utf-8",
    )
    return w, url


def refusal(table, column):
    return {"code": "E501", "relation_key": "public." + table, "column": column}


def install_stubs(monkeypatch, tmp_path, repo_root, returns_empty):
    rl = record_loader_module(repo_root)
    calls_log = tmp_path / "stub_calls.log"

    def empty_tables(postgres_url, schema, changed, tables, *, repo_root="."):
        with open(calls_log, "a", encoding="utf-8") as f:
            f.write(json.dumps({"fn": "empty_tables", "postgres_url": postgres_url, "schema": schema,
                                "changed": list(changed), "tables": list(tables)}) + "\n")
        if returns_empty:
            return []
        return sorted(changed)

    def load(target, duckdb_path, postgres_url, schema, batches, *, repo_root="."):
        counts = {}
        for b in batches:
            counts[field(b, "entity")] = len(list(field(b, "rows")))
        counts["factpull_provenance"] = 0
        with open(calls_log, "a", encoding="utf-8") as f:
            f.write(json.dumps({"fn": "load", "target": target, "schema": schema}) + "\n")
        return counts

    monkeypatch.setattr(rl, "empty_tables", empty_tables)
    monkeypatch.setattr(rl, "load", load)
    return calls_log


def read_calls(calls_log):
    if not calls_log.exists():
        return []
    return [json.loads(line) for line in calls_log.read_text(encoding="utf-8").splitlines() if line.strip()]


SHAPES = [
    ("new_column_no_blanks", {"t.csv": "id,name,city\n1,a,Oslo\n"},
     [("t", "city"), ("t", "name")], "t"),
    ("generated_key_needed", {"t.csv": "id,name\n1,a\n1,b\n"},
     [("t", "t_key")], "t"),
    ("renamed_column", {"t.csv": "id,w\n1,abc\n"},
     [("t", "w")], "t"),
    ("new_relationship", {"orders.csv": "order_id,customer_id\n10,1\n",
                          "customers.csv": "customer_id,name\n1,a\n"},
     [("orders", "customer_id")], "orders"),
]


@pytest.mark.parametrize("label,files,refusals,table", SHAPES, ids=[s[0] for s in SHAPES])
def test_refused_plan_empties_and_replans(tmp_path, monkeypatch, capsys, label, files, refusals, table):
    repo_root = str(tool_root())
    script, dmt_log, refused = write_fake_dmt(tmp_path)
    monkeypatch.setenv(build_task.DMT_ENV, str(script))
    w, url = make_workspace(tmp_path, files)
    refused.write_text(json.dumps({"refusals": [refusal(t, c) for t, c in refusals]}), encoding="utf-8")
    calls_log = install_stubs(monkeypatch, tmp_path, repo_root, returns_empty=False)

    rc = build_task.main(["build", "--workspace", str(w), "--force"], repo_root=repo_root)
    out = capsys.readouterr().out

    assert rc == 0, out
    assert dmt_log.read_text(encoding="utf-8").splitlines() == ["compile", "plan", "plan", "apply", "test"]

    calls = read_calls(calls_log)
    empties = [c for c in calls if c["fn"] == "empty_tables"]
    loads = [c for c in calls if c["fn"] == "load"]
    assert len(empties) == 1
    assert empties[0]["postgres_url"] == url
    assert empties[0]["schema"] == "public"
    assert empties[0]["changed"] == [table]
    assert table in empties[0]["tables"]
    assert len(loads) == 1
    assert calls.index(empties[0]) < calls.index(loads[0])

    emptied = "Emptied 1 table(s) to apply the new model: " + table
    assert emptied in out.splitlines(), out
    assert "Build complete" in out
    assert out.index(emptied) < out.index("Build complete")

    build_json = w / ".factpull" / "build.json"
    assert build_json.exists()


def test_empty_tables_returning_nothing_prints_no_emptied(tmp_path, monkeypatch, capsys):
    repo_root = str(tool_root())
    label, files, refusals, table = SHAPES[0]
    script, dmt_log, refused = write_fake_dmt(tmp_path)
    monkeypatch.setenv(build_task.DMT_ENV, str(script))
    w, url = make_workspace(tmp_path, files)
    refused.write_text(json.dumps({"refusals": [refusal(t, c) for t, c in refusals]}), encoding="utf-8")
    install_stubs(monkeypatch, tmp_path, repo_root, returns_empty=True)

    rc = build_task.main(["build", "--workspace", str(w), "--force"], repo_root=repo_root)
    out = capsys.readouterr().out

    assert rc == 0, out
    assert "Emptied" not in out