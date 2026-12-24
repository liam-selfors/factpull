# hotdocs-criterion: sha256:803394b9aaeafa237db94a2c9c74619ca407b160bd06a3ae2544ac2fdd398591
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
    gen = next(p for p in Path(build_task.__file__).resolve().parents if p.name == "gen")
    base = gen / "record-loader"
    if (base / "record_loader.py").is_file():
        path = base / "record_loader.py"
    else:
        path = base / "record_loader" / "__init__.py"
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


def _write_dmt(tmp_path):
    script = tmp_path / "fake_dmt"
    src = (
        "#!" + sys.executable + "\n"
        "import os, sys, shutil\n"
        "tmp = " + repr(str(tmp_path)) + "\n"
        "cmd = sys.argv[1] if len(sys.argv) > 1 else ''\n"
        "with open(os.path.join(tmp, 'dmt.log'), 'a') as f:\n"
        "    f.write(cmd + '\\n')\n"
        "if cmd == 'plan':\n"
        "    os.makedirs('target', exist_ok=True)\n"
        "    refused = os.path.join(tmp, 'refused.json')\n"
        "    if os.path.exists(refused):\n"
        "        shutil.copyfile(refused, os.path.join('target', 'plan.json'))\n"
        "        if not os.path.exists(os.path.join(tmp, 'keep')):\n"
        "            os.remove(refused)\n"
        "        code = 2\n"
        "        if os.path.exists(os.path.join(tmp, 'exit1')):\n"
        "            code = 1\n"
        "        sys.exit(code)\n"
        "    with open(os.path.join('target', 'plan.json'), 'w') as f:\n"
        "        f.write('{\"steps\": []}')\n"
        "    sys.exit(0)\n"
        "if cmd == 'apply':\n"
        "    template = os.path.join(tmp, 'template.duckdb')\n"
        "    if os.path.exists(template) and os.path.exists('profiles.yml'):\n"
        "        with open('profiles.yml') as f:\n"
        "            for line in f:\n"
        "                s = line.strip()\n"
        "                if s.startswith('path:'):\n"
        "                    p = s[len('path:'):].strip().strip('\\'').strip('\"')\n"
        "                    shutil.copyfile(template, p)\n"
        "                    break\n"
        "    sys.exit(0)\n"
        "if cmd == 'test':\n"
        "    print('Tests: 1 passed, 0 failed, 0 errored')\n"
        "sys.exit(0)\n"
    )
    script.write_text(src)
    script.chmod(script.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return script


def _setup(tmp_path, monkeypatch, target="postgres"):
    ws = tmp_path / "ws"
    (ws / "sources").mkdir(parents=True)
    (ws / "sources" / "t.csv").write_text("id,name,city\n1,a,Oslo\n")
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
        "target = " + repr(target) + "\n"
        "duckdb_path = " + repr(str(tmp_path / "factpull.duckdb")) + "\n"
        "postgres_url = " + repr(url) + "\n"
    )
    (ws / "factpull.toml").write_text(toml)
    dmt = _write_dmt(tmp_path)
    monkeypatch.setenv("FACTPULL_DMT", str(dmt))
    repo = tmp_path / "repo"
    repo.mkdir()

    rl = _record_loader()
    calls_path = tmp_path / "calls.log"
    state = {"raise": None}

    def fake_empty_tables(postgres_url, schema, changed, tables, *, repo_root="."):
        with open(calls_path, "a") as f:
            f.write(json.dumps(["empty_tables", postgres_url, schema, list(changed), list(tables)]) + "\n")
        if state["raise"] is not None:
            raise state["raise"]
        return ["t"]

    def fake_load(target, duckdb_path, postgres_url, schema, batches, *, repo_root="."):
        counts = {}
        for b in batches:
            counts[field(b, "entity")] = len(list(field(b, "rows")))
        counts["factpull_provenance"] = 0
        with open(calls_path, "a") as f:
            f.write(json.dumps(["load", target, schema]) + "\n")
        return counts

    monkeypatch.setattr(rl, "empty_tables", fake_empty_tables)
    monkeypatch.setattr(rl, "load", fake_load)
    return {"ws": ws, "repo": repo, "tmp": tmp_path, "calls": calls_path, "state": state, "rl": rl}


def _run(env, capsys, refused):
    tmp = env["tmp"]
    for p in (tmp / "dmt.log", env["calls"]):
        if p.exists():
            p.unlink()
    refused_path = tmp / "refused.json"
    if refused is None:
        if refused_path.exists():
            refused_path.unlink()
    else:
        refused_path.write_text(json.dumps(refused))
    fp = env["ws"] / ".factpull"
    fp.mkdir(exist_ok=True)
    (fp / "build.json").write_text(
        json.dumps({"config_sha256": "x", "factpull": "x", "ledger_sha256": "x"}, indent=2, sort_keys=True) + "\n"
    )
    capsys.readouterr()
    code = build_task.main(["build", "--workspace", str(env["ws"]), "--force"], repo_root=str(env["repo"]))
    out, err = capsys.readouterr()
    log = (tmp / "dmt.log").read_text().splitlines() if (tmp / "dmt.log").exists() else []
    calls = []
    if env["calls"].exists():
        calls = [json.loads(line) for line in env["calls"].read_text().splitlines() if line.strip()]
    return code, out, err, log, calls


def _names(calls, name):
    return [c for c in calls if c[0] == name]


REFUSALS = [
    {"refusals": [{"code": "E501", "relation_key": "public.notes", "column": "x"}]},
    {"refusals": [{"code": "E999", "relation_key": "public.t", "column": "city"}]},
    {"refusals": [{"code": "E501", "relation_key": "other.t", "column": "city"}]},
    {"refusals": []},
    {"steps": []},
]

T_CITY = {"refusals": [{"code": "E501", "relation_key": "public.t", "column": "city"}]}


def test_other_failed_plans_empty_nothing(tmp_path, monkeypatch, capsys):
    env = _setup(tmp_path, monkeypatch)
    for refused in REFUSALS:
        code, out, err, log, calls = _run(env, capsys, refused)
        assert code == 1, (refused, out, err)
        assert _names(calls, "empty_tables") == [], refused
        assert _names(calls, "load") == [], refused
        assert log == ["compile", "plan"], refused
        assert "Emptied" not in out, refused
        assert "factpull: dmt plan failed (exit 2)" in err, refused
        assert "the tables are empty" not in err, refused


def test_plan_exit_1_empties_nothing(tmp_path, monkeypatch, capsys):
    env = _setup(tmp_path, monkeypatch)
    (tmp_path / "exit1").write_text("")
    code, out, err, log, calls = _run(env, capsys, T_CITY)
    assert code == 1
    assert _names(calls, "empty_tables") == []


def test_never_plans_a_third_time(tmp_path, monkeypatch, capsys):
    env = _setup(tmp_path, monkeypatch)
    (tmp_path / "keep").write_text("")
    code, out, err, log, calls = _run(env, capsys, T_CITY)
    assert code == 1
    assert log == ["compile", "plan", "plan"]
    assert len(_names(calls, "empty_tables")) == 1
    lines = [line for line in err.splitlines() if line.strip()]
    assert lines[-1] == "factpull: the tables are empty until the next successful build"
    assert not (env["ws"] / ".factpull" / "build.json").exists()


def test_empty_tables_load_error(tmp_path, monkeypatch, capsys):
    env = _setup(tmp_path, monkeypatch)
    env["state"]["raise"] = env["rl"].LoadError("boom")
    code, out, err, log, calls = _run(env, capsys, T_CITY)
    assert code == 1
    assert log == ["compile", "plan"]
    assert "factpull: load failed: boom" in err
    assert not (env["ws"] / ".factpull" / "build.json").exists()


def test_duckdb_never_replans(tmp_path, monkeypatch, capsys):
    env = _setup(tmp_path, monkeypatch, target="duckdb")
    code, out, err, log, calls = _run(env, capsys, T_CITY)
    assert code == 1
    assert log == ["compile", "plan"]
    assert _names(calls, "empty_tables") == []