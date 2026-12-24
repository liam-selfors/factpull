# hotdocs-criterion: sha256:8254e1a5924fceb2a389641cc5a06710de4d67f5ae4e9e3b117b5b380de6becc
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


def _record_loader(monkeypatch):
    gen = next(p for p in Path(build_task.__file__).resolve().parents if p.name == "gen")
    base = gen / "record-loader"
    path = base / "record_loader.py"
    if not path.is_file():
        path = base / "record_loader" / "__init__.py"
    existing = sys.modules.get("record_loader")
    if existing is not None and getattr(existing, "__file__", None) and \
            os.path.realpath(existing.__file__) == os.path.realpath(str(path)):
        return existing
    monkeypatch.setitem(sys.modules, "record_loader", existing)
    return load_module(str(path), "record_loader")


def _free_port():
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    return port


def _refusal(table, column, code="E501", relation_key=None):
    if relation_key is None:
        relation_key = "public." + table
    return {"code": code, "relation_key": relation_key, "column": column,
            "message": "column " + column + " of " + table + " refused"}


def _setup(tmp_path, monkeypatch, name, *, target="postgres", plan_exit=2, keep=False,
           refused=None, empty_raises=None, empty_returns=None):
    case = tmp_path / name
    case.mkdir()
    ws = case / "ws"
    (ws / "sources").mkdir(parents=True)
    (ws / "sources" / "t.csv").write_text("id,name,city\n1,a,Oslo\n", encoding="utf-8")
    (ws / ".factpull").mkdir()
    pg_url = "postgresql://factpull@127.0.0.1:" + str(_free_port()) + "/factpull"
    toml = (
        "[sources]\n"
        "paths = [\"sources\"]\n"
        "\n"
        "[model]\n"
        "provider = \"none\"\n"
        "\n"
        "[output]\n"
        "target = " + repr(target) + "\n"
        "duckdb_path = " + repr(str(case / "fp.duckdb")) + "\n"
    )
    if target == "postgres":
        toml += "postgres_url = " + repr(pg_url) + "\n"
    (ws / "factpull.toml").write_text(toml, encoding="utf-8")

    log = case / "dmt.log"
    refused_path = case / "refused.json"
    template = case / "template.duckdb"
    if refused is not None:
        refused_path.write_text(json.dumps(refused), encoding="utf-8")

    script = (
        "#!" + sys.executable + "\n"
        "import json, os, re, shutil, sys\n"
        "LOG = " + repr(str(log)) + "\n"
        "REFUSED = " + repr(str(refused_path)) + "\n"
        "TEMPLATE = " + repr(str(template)) + "\n"
        "PLAN_EXIT = " + repr(plan_exit) + "\n"
        "KEEP = " + repr(keep) + "\n"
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
        "        f.write(json.dumps({'steps': []}))\n"
        "    sys.exit(0)\n"
        "if cmd == 'apply':\n"
        "    if os.path.exists(TEMPLATE) and os.path.exists('profiles.yml'):\n"
        "        with open('profiles.yml') as f:\n"
        "            for line in f:\n"
        "                m = re.match(r'^\\s*path:\\s*(.+?)\\s*$', line)\n"
        "                if m:\n"
        "                    p = m.group(1)\n"
        "                    if len(p) >= 2 and p[0] == p[-1] and p[0] in '\\'\"':\n"
        "                        p = p[1:-1]\n"
        "                    shutil.copyfile(TEMPLATE, p)\n"
        "                    break\n"
        "    sys.exit(0)\n"
        "if cmd == 'test':\n"
        "    print('Tests: 1 passed, 0 failed, 0errored'.replace('0errored', '0 errored'))\n"
        "sys.exit(0)\n"
    )
    dmt = case / "fake_dmt"
    dmt.write_text(script, encoding="utf-8")
    dmt.chmod(dmt.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    monkeypatch.setenv("FACTPULL_DMT", str(dmt))

    rl = _record_loader(monkeypatch)
    empty_log = case / "empty.log"
    load_log = case / "load.log"

    def empty_tables(postgres_url, schema, changed, tables, *, repo_root="."):
        with open(str(empty_log), "a", encoding="utf-8") as f:
            f.write(json.dumps([postgres_url, schema, list(changed), list(tables)]) + "\n")
        if empty_raises is not None:
            raise rl.LoadError(empty_raises)
        if empty_returns is not None:
            return list(empty_returns)
        return sorted(set(changed))

    def load(target, duckdb_path, postgres_url, schema, batches, *, repo_root="."):
        with open(str(load_log), "a", encoding="utf-8") as f:
            f.write(json.dumps([target, schema]) + "\n")
        out = {}
        for b in batches:
            out[field(b, "entity")] = len(field(b, "rows"))
        out["factpull_provenance"] = 0
        return out

    monkeypatch.setattr(rl, "empty_tables", empty_tables)
    monkeypatch.setattr(rl, "load", load)

    build_json = ws / ".factpull" / "build.json"
    build_json.write_text(json.dumps({"config_sha256": "0" * 64, "factpull": "x",
                                      "ledger_sha256": "0" * 64}, indent=2, sort_keys=True) + "\n",
                          encoding="utf-8")
    repo_root = case / "repo"
    repo_root.mkdir()
    return {"ws": str(ws), "log": log, "empty_log": empty_log, "load_log": load_log,
            "build_json": build_json, "repo_root": str(repo_root)}


def _lines(path):
    if not path.exists():
        return []
    return [l for l in path.read_text(encoding="utf-8").splitlines() if l.strip()]


def _run(env):
    return build_task.main(["build", "--workspace", env["ws"], "--force"], repo_root=env["repo_root"])


@pytest.mark.parametrize("refused", [
    {"refusals": [_refusal("notes", "x")]},
    {"refusals": [_refusal("t", "city", code="E999")]},
    {"refusals": [_refusal("t", "city", relation_key="other.t")]},
    {"refusals": []},
    {"steps": []},
], ids=["not-in-model", "other-code", "other-schema", "empty-refusals", "no-refusals"])
def test_other_failed_plan_empties_nothing(tmp_path, monkeypatch, capsys, refused):
    env = _setup(tmp_path, monkeypatch, "case", refused=refused)
    rc = _run(env)
    out, err = capsys.readouterr()
    assert rc == 1
    assert _lines(env["empty_log"]) == []
    assert _lines(env["load_log"]) == []
    assert _lines(env["log"]) == ["compile", "plan"]
    assert "Emptied" not in out
    assert "factpull: dmt plan failed (exit 2)" in err
    assert "the tables are empty" not in err


def test_plan_exit_1_empties_nothing(tmp_path, monkeypatch, capsys):
    env = _setup(tmp_path, monkeypatch, "case", plan_exit=1,
                 refused={"refusals": [_refusal("t", "city")]})
    rc = _run(env)
    capsys.readouterr()
    assert rc == 1
    assert _lines(env["empty_log"]) == []


def test_refuses_every_plan_never_plans_a_third_time(tmp_path, monkeypatch, capsys):
    env = _setup(tmp_path, monkeypatch, "case", keep=True,
                 refused={"refusals": [_refusal("t", "city")]})
    rc = _run(env)
    out, err = capsys.readouterr()
    assert rc == 1
    assert _lines(env["log"]) == ["compile", "plan", "plan"]
    assert len(_lines(env["empty_log"])) == 1
    err_lines = [l for l in err.splitlines() if l.strip()]
    assert err_lines
    assert err_lines[-1] == "factpull: the tables are empty until the next successful build"
    assert not env["build_json"].exists()


def test_empty_tables_load_error(tmp_path, monkeypatch, capsys):
    env = _setup(tmp_path, monkeypatch, "case", empty_raises="boom",
                 refused={"refusals": [_refusal("t", "city")]})
    rc = _run(env)
    out, err = capsys.readouterr()
    assert rc == 1
    assert _lines(env["log"]) == ["compile", "plan"]
    assert "factpull: load failed: boom" in err
    assert not env["build_json"].exists()


def test_duckdb_target_does_not_replan(tmp_path, monkeypatch, capsys):
    env = _setup(tmp_path, monkeypatch, "case", target="duckdb",
                 refused={"refusals": [_refusal("t", "city")]})
    rc = _run(env)
    capsys.readouterr()
    assert rc == 1
    assert _lines(env["log"]) == ["compile", "plan"]
    assert _lines(env["empty_log"]) == []