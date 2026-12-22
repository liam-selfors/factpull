# hotdocs-criterion: sha256:dd25f4c264a986732ba309f4aa019c8b4a087a0a1bc6757c1257c43f0dd5a7a5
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


def _gen_dir():
    return next(p for p in Path(build_task.__file__).resolve().parents if p.name == "gen")


def _record_loader():
    gen = _gen_dir()
    base = gen / "record-loader"
    flat = base / "record_loader.py"
    path = flat if flat.is_file() else base / "record_loader" / "__init__.py"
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


FAKE_DMT_BODY = (
    "import os, shutil, sys\n"
    "args = sys.argv[1:]\n"
    "cmd = args[0] if args else ''\n"
    "with open(os.path.join(TMP, 'dmt.log'), 'a') as f:\n"
    "    f.write(cmd + '\\n')\n"
    "if cmd == 'apply':\n"
    "    tpl = os.path.join(TMP, 'template.duckdb')\n"
    "    if os.path.exists(tpl) and os.path.exists('profiles.yml'):\n"
    "        for line in open('profiles.yml'):\n"
    "            s = line.strip()\n"
    "            if s.startswith('path:'):\n"
    "                p = s[5:].strip().strip('\"').strip(\"'\")\n"
    "                shutil.copyfile(tpl, p)\n"
    "    sys.exit(0)\n"
    "if cmd == 'plan':\n"
    "    os.makedirs('target', exist_ok=True)\n"
    "    refused = os.path.join(TMP, 'refused.json')\n"
    "    if os.path.exists(refused):\n"
    "        shutil.copyfile(refused, os.path.join('target', 'plan.json'))\n"
    "        if not os.path.exists(os.path.join(TMP, 'keep')):\n"
    "            os.remove(refused)\n"
    "        code = 2\n"
    "        pe = os.path.join(TMP, 'plan_exit')\n"
    "        if os.path.exists(pe):\n"
    "            code = int(open(pe).read().strip())\n"
    "        sys.exit(code)\n"
    "    with open(os.path.join('target', 'plan.json'), 'w') as f:\n"
    "        f.write('{\"steps\": []}')\n"
    "    sys.exit(0)\n"
    "if cmd == 'test':\n"
    "    print('Tests: 1 passed, 0 failed, 0 errored')\n"
    "sys.exit(0)\n"
)


def _refusal(relation_key, column, code="E501"):
    return {
        "code": code,
        "relation_key": relation_key,
        "column": column,
        "message": "column " + column + " is required and the table has rows",
    }


class Env:
    pass


def _setup(tmp_path, monkeypatch, target="postgres"):
    env = Env()
    env.tmp = tmp_path
    ws = tmp_path / "ws"
    (ws / "sources").mkdir(parents=True)
    (ws / "sources" / "t.csv").write_text("id,name,city\n1,a,Oslo\n", encoding="utf-8")
    port = _free_port()
    env.postgres_url = "postgresql://factpull@127.0.0.1:" + str(port) + "/factpull"
    toml = (
        "[sources]\n"
        "paths = [" + json.dumps(str(ws / "sources")) + "]\n"
        "\n"
        "[model]\n"
        "provider = \"none\"\n"
        "\n"
        "[output]\n"
        "project_dir = " + json.dumps(str(ws / "model")) + "\n"
        "target = " + json.dumps(target) + "\n"
        "duckdb_path = " + json.dumps(str(tmp_path / "factpull.duckdb")) + "\n"
        "postgres_url = " + json.dumps(env.postgres_url) + "\n"
    )
    (ws / "factpull.toml").write_text(toml, encoding="utf-8")
    env.ws = ws

    dmt = tmp_path / "fake_dmt"
    dmt.write_text(
        "#!" + sys.executable + "\n" + "TMP = " + repr(str(tmp_path)) + "\n" + FAKE_DMT_BODY,
        encoding="utf-8",
    )
    dmt.chmod(dmt.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    monkeypatch.setenv("FACTPULL_DMT", str(dmt))
    monkeypatch.delenv("FACTPULL_PG_PASSWORD", raising=False)

    gen = _gen_dir()
    env.repo_root = str(gen.parent)
    monkeypatch.chdir(env.repo_root)

    rl = _record_loader()
    env.rl = rl
    env.empty_calls = []
    env.load_calls = []
    env.empty_raises = None

    def empty_tables(postgres_url, schema, changed, tables, *, repo_root="."):
        env.empty_calls.append((postgres_url, schema, list(changed), list(tables)))
        if env.empty_raises is not None:
            raise env.empty_raises
        return ["t"]

    def load(target, duckdb_path, postgres_url, schema, batches, *, repo_root="."):
        env.load_calls.append((target, duckdb_path, postgres_url, schema))
        result = {}
        for b in batches:
            name = b["entity"] if isinstance(b, dict) else getattr(b, "entity")
            rows = b["rows"] if isinstance(b, dict) else getattr(b, "rows")
            result[name] = len(rows)
        result["factpull_provenance"] = 0
        return result

    monkeypatch.setattr(rl, "empty_tables", empty_tables)
    monkeypatch.setattr(rl, "load", load)
    return env


def _prepare_run(env, refused):
    log = env.tmp / "dmt.log"
    if log.exists():
        log.unlink()
    rj = env.tmp / "refused.json"
    if rj.exists():
        rj.unlink()
    if refused is not None:
        rj.write_text(json.dumps(refused), encoding="utf-8")
    env.empty_calls.clear()
    env.load_calls.clear()
    fp = env.ws / ".factpull"
    fp.mkdir(parents=True, exist_ok=True)
    (fp / "build.json").write_text(
        json.dumps(
            {"config_sha256": "0" * 64, "factpull": "unknown", "ledger_sha256": "0" * 64},
            indent=2,
            sort_keys=True,
        )
        + "\n",
        encoding="utf-8",
    )


def _run(env):
    return build_task.main(
        ["build", "--workspace", str(env.ws), "--force"], repo_root=env.repo_root
    )


def _dmt_log(env):
    log = env.tmp / "dmt.log"
    if not log.exists():
        return []
    return [line for line in log.read_text(encoding="utf-8").splitlines() if line.strip()]


REFUSED_VARIANTS = [
    {"refusals": [_refusal("public.notes", "x")]},
    {"refusals": [_refusal("public.t", "city", code="E999")]},
    {"refusals": [_refusal("other.t", "city")]},
    {"refusals": []},
    {"steps": []},
]


@pytest.mark.parametrize("refused", REFUSED_VARIANTS)
def test_other_refusals_empty_nothing(tmp_path, monkeypatch, capsys, refused):
    env = _setup(tmp_path, monkeypatch)
    _prepare_run(env, refused)
    capsys.readouterr()
    code = _run(env)
    out, err = capsys.readouterr()
    assert code == 1
    assert env.empty_calls == []
    assert env.load_calls == []
    assert _dmt_log(env) == ["compile", "plan"]
    assert "Emptied" not in out
    assert "factpull: dmt plan failed (exit 2)" in err
    assert "the tables are empty" not in err


def test_plan_exit_1_empties_nothing(tmp_path, monkeypatch, capsys):
    env = _setup(tmp_path, monkeypatch)
    _prepare_run(env, {"refusals": [_refusal("public.t", "city")]})
    (tmp_path / "plan_exit").write_text("1", encoding="utf-8")
    capsys.readouterr()
    code = _run(env)
    capsys.readouterr()
    assert code == 1
    assert env.empty_calls == []


def test_refuses_every_plan_plans_twice_only(tmp_path, monkeypatch, capsys):
    env = _setup(tmp_path, monkeypatch)
    _prepare_run(env, {"refusals": [_refusal("public.t", "city")]})
    (tmp_path / "keep").write_text("1", encoding="utf-8")
    capsys.readouterr()
    code = _run(env)
    out, err = capsys.readouterr()
    assert code == 1
    assert _dmt_log(env) == ["compile", "plan", "plan"]
    assert len(env.empty_calls) == 1
    lines = [line for line in err.splitlines() if line.strip()]
    assert lines, err
    assert lines[-1] == "factpull: the tables are empty until the next successful build"
    assert not (env.ws / ".factpull" / "build.json").exists()


def test_empty_tables_load_error(tmp_path, monkeypatch, capsys):
    env = _setup(tmp_path, monkeypatch)
    env.empty_raises = env.rl.LoadError("boom")
    _prepare_run(env, {"refusals": [_refusal("public.t", "city")]})
    capsys.readouterr()
    code = _run(env)
    out, err = capsys.readouterr()
    assert code == 1
    assert _dmt_log(env) == ["compile", "plan"]
    assert "factpull: load failed: boom" in err
    assert not (env.ws / ".factpull" / "build.json").exists()


def test_duckdb_target_never_replans(tmp_path, monkeypatch, capsys):
    env = _setup(tmp_path, monkeypatch, target="duckdb")
    _prepare_run(env, {"refusals": [_refusal("public.t", "city")]})
    capsys.readouterr()
    code = _run(env)
    capsys.readouterr()
    assert code == 1
    assert _dmt_log(env) == ["compile", "plan"]
    assert env.empty_calls == []