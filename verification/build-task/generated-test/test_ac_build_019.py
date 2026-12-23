# hotdocs-criterion: sha256:5bda20028092e1618f10f5f1fe4c6ea990881bc32ba925b73de04ac9fe94bcde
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
    try:
        here = Path(build_task.__file__).resolve()
    except Exception:
        return Path.cwd()
    for p in here.parents:
        if p.name == "gen":
            return p.parent
    if (Path.cwd() / "gen").is_dir():
        return Path.cwd()
    return here.parent


def record_loader_path(root):
    base = Path(root) / "gen" / "record-loader"
    flat = base / "record_loader.py"
    if flat.is_file():
        return flat
    pkg = base / "record_loader" / "__init__.py"
    if pkg.is_file():
        return pkg
    return flat


def record_loader_module(root):
    path = record_loader_path(root)
    existing = sys.modules.get("record_loader")
    if existing is not None and getattr(existing, "__file__", None):
        try:
            if Path(existing.__file__).resolve() == path.resolve():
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


def write_fake_dmt(tmp_path, log_path, refused_path, plan_exit, keep):
    script = tmp_path / "fake_dmt.py"
    template = str(tmp_path / "template.duckdb")
    src = (
        "#!" + sys.executable + "\n"
        "import os, sys, shutil\n"
        "LOG = " + repr(str(log_path)) + "\n"
        "REFUSED = " + repr(str(refused_path)) + "\n"
        "TEMPLATE = " + repr(template) + "\n"
        "PLAN_EXIT = " + repr(int(plan_exit)) + "\n"
        "KEEP = " + repr(bool(keep)) + "\n"
        "cmd = sys.argv[1] if len(sys.argv) > 1 else ''\n"
        "with open(LOG, 'a') as f:\n"
        "    f.write(cmd + '\\n')\n"
        "if cmd == 'plan':\n"
        "    os.makedirs('target', exist_ok=True)\n"
        "    if os.path.exists(REFUSED):\n"
        "        shutil.copyfile(REFUSED, os.path.join('target', 'plan.json'))\n"
        "        if not KEEP:\n"
        "            os.remove(REFUSED)\n"
        "        sys.exit(PLAN_EXIT)\n"
        "    with open(os.path.join('target', 'plan.json'), 'w') as f:\n"
        "        f.write('{\"steps\": []}')\n"
        "    sys.exit(0)\n"
        "if cmd == 'apply':\n"
        "    if os.path.exists(TEMPLATE) and os.path.exists('profiles.yml'):\n"
        "        with open('profiles.yml') as f:\n"
        "            for line in f:\n"
        "                s = line.strip()\n"
        "                if s.startswith('path:'):\n"
        "                    p = s[len('path:'):].strip().strip('\\'\"')\n"
        "                    shutil.copyfile(TEMPLATE, p)\n"
        "                    break\n"
        "if cmd == 'test':\n"
        "    print('Tests: 1 passed, 0 failed, 0 errored')\n"
        "sys.exit(0)\n"
    )
    script.write_text(src)
    script.chmod(script.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return script


def refusal(table, column, code="E501", schema="public"):
    return {
        "code": code,
        "relation_key": schema + "." + table,
        "column": column,
        "message": "column " + column + " would be lost",
    }


def setup_build(tmp_path, monkeypatch, refused, *, target="postgres", plan_exit=2,
                keep=False, empty_raises=None):
    root = tool_root()
    w = tmp_path / "w"
    (w / "sources").mkdir(parents=True)
    (w / "sources" / "t.csv").write_text("id,name,city\n1,a,Oslo\n")
    url = "postgresql://factpull@127.0.0.1:" + str(free_port()) + "/factpull"
    toml = (
        "[sources]\n"
        "paths = [\"sources\"]\n"
        "\n"
        "[model]\n"
        "provider = \"none\"\n"
        "\n"
        "[output]\n"
        "project_dir = \"model\"\n"
        "target = " + json.dumps(target) + "\n"
        "duckdb_path = " + json.dumps(str(tmp_path / "factpull.duckdb")) + "\n"
        "postgres_url = " + json.dumps(url) + "\n"
    )
    (w / "factpull.toml").write_text(toml)

    refused_path = tmp_path / "refused.json"
    refused_path.write_text(json.dumps(refused))

    dmt_log = tmp_path / "dmt.log"
    script = write_fake_dmt(tmp_path, dmt_log, refused_path, plan_exit, keep)
    monkeypatch.setenv(build_task.DMT_ENV, str(script))

    build_json = w / ".factpull" / "build.json"
    build_json.parent.mkdir(parents=True, exist_ok=True)
    build_json.write_text(json.dumps({
        "config_sha256": "0" * 64,
        "factpull": "unknown",
        "ledger_sha256": "0" * 64,
    }, indent=2, sort_keys=True) + "\n")

    empty_log = tmp_path / "empty_tables.log"
    load_log = tmp_path / "load.log"
    rl = record_loader_module(root)

    def fake_empty_tables(postgres_url, schema, changed, tables, *, repo_root="."):
        with open(str(empty_log), "a") as f:
            f.write(json.dumps({"postgres_url": postgres_url, "schema": schema,
                                "changed": list(changed), "tables": list(tables)}) + "\n")
        if empty_raises is not None:
            raise rl.LoadError(empty_raises)
        return ["t"]

    def fake_load(target_, duckdb_path, postgres_url, schema, batches, *, repo_root="."):
        counts = {}
        prov = 0
        for b in batches:
            counts[field(b, "entity")] = len(field(b, "rows"))
            for _ in field(b, "provenance"):
                prov += 1
        counts["factpull_provenance"] = prov
        with open(str(load_log), "a") as f:
            f.write(json.dumps({"target": target_, "schema": schema}) + "\n")
        return counts

    monkeypatch.setattr(rl, "empty_tables", fake_empty_tables)
    monkeypatch.setattr(rl, "load", fake_load)

    return {
        "w": str(w),
        "root": str(root),
        "dmt_log": dmt_log,
        "empty_log": empty_log,
        "load_log": load_log,
        "build_json": build_json,
    }


def read_lines(path):
    if not path.exists():
        return []
    return [line for line in path.read_text().splitlines() if line.strip()]


def run(ctx):
    return build_task.main(["build", "--workspace", ctx["w"], "--force"], repo_root=ctx["root"])


@pytest.mark.parametrize("refused", [
    {"refusals": [refusal("notes", "x")]},
    {"refusals": [refusal("t", "city", code="E999")]},
    {"refusals": [refusal("t", "city", schema="other")]},
    {"refusals": []},
    {"steps": []},
], ids=["not-in-model", "other-code", "other-schema", "empty-refusals", "no-refusals"])
def test_other_refusals_empty_nothing(tmp_path, monkeypatch, capsys, refused):
    ctx = setup_build(tmp_path, monkeypatch, refused)
    rc = run(ctx)
    out, err = capsys.readouterr()
    assert rc == 1
    assert read_lines(ctx["empty_log"]) == []
    assert read_lines(ctx["load_log"]) == []
    assert read_lines(ctx["dmt_log"]) == ["compile", "plan"]
    assert "Emptied" not in out
    assert "factpull: dmt plan failed (exit 2)" in err
    assert "the tables are empty" not in err


def test_plan_exit_1_empties_nothing(tmp_path, monkeypatch, capsys):
    ctx = setup_build(tmp_path, monkeypatch, {"refusals": [refusal("t", "city")]}, plan_exit=1)
    rc = run(ctx)
    capsys.readouterr()
    assert rc == 1
    assert read_lines(ctx["empty_log"]) == []


def test_second_refusal_never_plans_a_third_time(tmp_path, monkeypatch, capsys):
    ctx = setup_build(tmp_path, monkeypatch, {"refusals": [refusal("t", "city")]}, keep=True)
    rc = run(ctx)
    out, err = capsys.readouterr()
    assert rc == 1
    assert read_lines(ctx["dmt_log"]) == ["compile", "plan", "plan"]
    assert len(read_lines(ctx["empty_log"])) == 1
    err_lines = [line for line in err.splitlines() if line.strip()]
    assert err_lines
    assert err_lines[-1] == "factpull: the tables are empty until the next successful build"
    assert not ctx["build_json"].exists()


def test_empty_tables_load_error(tmp_path, monkeypatch, capsys):
    ctx = setup_build(tmp_path, monkeypatch, {"refusals": [refusal("t", "city")]},
                      empty_raises="boom")
    rc = run(ctx)
    out, err = capsys.readouterr()
    assert rc == 1
    assert read_lines(ctx["dmt_log"]) == ["compile", "plan"]
    assert "factpull: load failed: boom" in err
    assert not ctx["build_json"].exists()


def test_duckdb_target_does_not_replan(tmp_path, monkeypatch, capsys):
    ctx = setup_build(tmp_path, monkeypatch, {"refusals": [refusal("t", "city")]},
                      target="duckdb")
    rc = run(ctx)
    capsys.readouterr()
    assert rc == 1
    assert read_lines(ctx["dmt_log"]) == ["compile", "plan"]
    assert read_lines(ctx["empty_log"]) == []