# hotdocs-criterion: sha256:4682e4b6e684c2faa2c961c3cf0675abeaea4ff87c32eb9f70dd32807df6c119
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
    for p in Path(build_task.__file__).resolve().parents:
        if p.name == "gen":
            return p.parent
    return None


def repo_root():
    root = tool_root()
    if root is not None:
        return str(root)
    return os.getcwd()


def dependency_path(slug, module_name):
    candidates = []
    rr = Path(repo_root())
    if (rr / "gen" / slug).is_dir():
        candidates.append(rr / "gen" / slug)
    tr = tool_root()
    if tr is not None and (tr / "gen" / slug).is_dir():
        candidates.append(tr / "gen" / slug)
    for base in candidates:
        flat = base / (module_name + ".py")
        if flat.is_file():
            return flat
        pkg = base / module_name / "__init__.py"
        if pkg.is_file():
            return pkg
    return None


def record_loader_module():
    path = dependency_path("record-loader", "record_loader")
    if path is None:
        pytest.skip("record-loader module not found")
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


def refusal(table, column, code="E501", relation_key=None):
    if relation_key is None:
        relation_key = "public." + table
    return {
        "code": code,
        "relation_key": relation_key,
        "column": column,
        "message": "column " + column + " of " + table + " cannot be changed while the table has rows",
    }


def write_fake_dmt(tmp, log_path, refused_path, template_path):
    script = tmp / "fake_dmt.py"
    src = (
        "#!" + sys.executable + "\n"
        "import os, sys, shutil\n"
        "LOG = " + repr(str(log_path)) + "\n"
        "REFUSED = " + repr(str(refused_path)) + "\n"
        "TEMPLATE = " + repr(str(template_path)) + "\n"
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
        "                    dest = s[len('path:'):].strip().strip(\"'\\\"\")\n"
        "        if dest:\n"
        "            shutil.copyfile(TEMPLATE, dest)\n"
        "    sys.exit(0)\n"
        "if cmd == 'plan':\n"
        "    os.makedirs('target', exist_ok=True)\n"
        "    if os.path.exists(REFUSED):\n"
        "        shutil.copyfile(REFUSED, os.path.join('target', 'plan.json'))\n"
        "        if os.environ.get('FAKE_DMT_KEEP_REFUSED') != '1':\n"
        "            os.remove(REFUSED)\n"
        "        sys.exit(int(os.environ.get('FAKE_DMT_PLAN_EXIT', '2')))\n"
        "    with open(os.path.join('target', 'plan.json'), 'w', encoding='utf-8') as f:\n"
        "        f.write('{\"steps\": []}')\n"
        "    sys.exit(0)\n"
        "if cmd == 'test':\n"
        "    print('Tests: 1 passed, 0 failed, 0 errored')\n"
        "sys.exit(0)\n"
    )
    script.write_text(src, encoding="utf-8")
    script.chmod(script.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return script


_COUNTER = [0]


def run_build(tmp_path, monkeypatch, capsys, refused, *, target="postgres",
              plan_exit=None, keep=False, empty_raises=None):
    _COUNTER[0] += 1
    tmp = tmp_path / ("case" + str(_COUNTER[0]))
    tmp.mkdir()
    w = tmp / "w"
    (w / "sources").mkdir(parents=True)
    (w / "sources" / "t.csv").write_text("id,name,city\n1,a,Oslo\n", encoding="utf-8")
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
        "target = " + json.dumps(target) + "\n"
        "duckdb_path = " + json.dumps(str(tmp / "fp.duckdb")) + "\n"
        "postgres_url = " + json.dumps(url) + "\n"
    )
    (w / "factpull.toml").write_text(toml, encoding="utf-8")

    dmt_log = tmp / "dmt.log"
    refused_path = tmp / "refused.json"
    refused_path.write_text(json.dumps(refused), encoding="utf-8")
    script = write_fake_dmt(tmp, dmt_log, refused_path, tmp / "template.duckdb")
    monkeypatch.setenv("FACTPULL_DMT", str(script))
    if plan_exit is None:
        monkeypatch.delenv("FAKE_DMT_PLAN_EXIT", raising=False)
    else:
        monkeypatch.setenv("FAKE_DMT_PLAN_EXIT", str(plan_exit))
    if keep:
        monkeypatch.setenv("FAKE_DMT_KEEP_REFUSED", "1")
    else:
        monkeypatch.delenv("FAKE_DMT_KEEP_REFUSED", raising=False)

    rl = record_loader_module()
    empty_log = tmp / "empty_tables.log"
    load_log = tmp / "load.log"

    def fake_empty_tables(postgres_url, schema, changed, tables, *, repo_root="."):
        with open(empty_log, "a", encoding="utf-8") as f:
            f.write(json.dumps({"postgres_url": postgres_url, "schema": schema,
                                "changed": list(changed), "tables": list(tables)}) + "\n")
        if empty_raises is not None:
            raise rl.LoadError(empty_raises)
        return sorted(set(changed))

    def fake_load(target, duckdb_path, postgres_url, schema, batches, *, repo_root="."):
        counts = {}
        total = 0
        for b in batches:
            counts[field(b, "entity")] = len(list(field(b, "rows")))
            total += sum(1 for _ in field(b, "provenance"))
        counts["factpull_provenance"] = total
        with open(load_log, "a", encoding="utf-8") as f:
            f.write(json.dumps({"target": target, "schema": schema}) + "\n")
        return counts

    monkeypatch.setattr(rl, "empty_tables", fake_empty_tables)
    monkeypatch.setattr(rl, "load", fake_load)

    build_json = w / ".factpull" / "build.json"
    build_json.parent.mkdir(parents=True, exist_ok=True)
    build_json.write_text(json.dumps({"config_sha256": "0" * 64, "factpull": "unknown",
                                      "ledger_sha256": "0" * 64}, indent=2, sort_keys=True) + "\n",
                          encoding="utf-8")

    capsys.readouterr()
    rc = build_task.main(["build", "--workspace", str(w), "--force"], repo_root=repo_root())
    captured = capsys.readouterr()

    def lines(p):
        return p.read_text(encoding="utf-8").splitlines() if p.exists() else []

    return {
        "rc": rc,
        "out": captured.out,
        "err": captured.err,
        "dmt": lines(dmt_log),
        "empty": [json.loads(x) for x in lines(empty_log)],
        "load": lines(load_log),
        "build_json": build_json,
    }


OTHER_FAILURES = [
    {"refusals": [refusal("notes", "x")]},
    {"refusals": [refusal("t", "city", code="E999")]},
    {"refusals": [refusal("t", "city", relation_key="other.t")]},
    {"refusals": []},
    {"steps": []},
]


@pytest.mark.parametrize("refused", OTHER_FAILURES,
                         ids=["not_in_model", "code_e999", "other_schema", "empty_refusals", "no_refusals_key"])
def test_other_refusals_empty_nothing(tmp_path, monkeypatch, capsys, refused):
    r = run_build(tmp_path, monkeypatch, capsys, refused)
    assert r["rc"] == 1
    assert r["empty"] == []
    assert r["load"] == []
    assert r["dmt"] == ["compile", "plan"]
    assert "Emptied" not in r["out"]
    assert "factpull: dmt plan failed (exit 2)" in r["err"]
    assert "the tables are empty" not in r["err"]


def test_plan_exit_1_empties_nothing(tmp_path, monkeypatch, capsys):
    r = run_build(tmp_path, monkeypatch, capsys, {"refusals": [refusal("t", "city")]}, plan_exit=1)
    assert r["rc"] == 1
    assert r["empty"] == []


def test_never_plans_a_third_time(tmp_path, monkeypatch, capsys):
    r = run_build(tmp_path, monkeypatch, capsys, {"refusals": [refusal("t", "city")]}, keep=True)
    assert r["rc"] == 1
    assert r["dmt"] == ["compile", "plan", "plan"]
    assert len(r["empty"]) == 1
    err_lines = [ln for ln in r["err"].splitlines() if ln.strip() != ""]
    assert err_lines
    assert err_lines[-1] == "factpull: the tables are empty until the next successful build"
    assert not r["build_json"].exists()


def test_empty_tables_load_error(tmp_path, monkeypatch, capsys):
    r = run_build(tmp_path, monkeypatch, capsys, {"refusals": [refusal("t", "city")]}, empty_raises="boom")
    assert r["rc"] == 1
    assert r["dmt"] == ["compile", "plan"]
    assert "factpull: load failed: boom" in r["err"]
    assert not r["build_json"].exists()


def test_duckdb_target_does_not_replan(tmp_path, monkeypatch, capsys):
    r = run_build(tmp_path, monkeypatch, capsys, {"refusals": [refusal("t", "city")]}, target="duckdb")
    assert r["rc"] == 1
    assert r["dmt"] == ["compile", "plan"]
    assert r["empty"] == []