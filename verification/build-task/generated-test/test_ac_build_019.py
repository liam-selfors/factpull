# hotdocs-criterion: sha256:538178d70eb8fd707a25e83ca95f583f7fb46eee622105d7aacb788d7f0db0ec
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


def record_loader_module():
    gen = next(p for p in Path(build_task.__file__).resolve().parents if p.name == "gen")
    base = gen / "record-loader"
    if (base / "record_loader.py").is_file():
        path = base / "record_loader.py"
    else:
        path = base / "record_loader" / "__init__.py"
    existing = sys.modules.get("record_loader")
    existing_file = getattr(existing, "__file__", None) if existing is not None else None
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
    return {
        "code": code,
        "relation_key": relation_key if relation_key is not None else "public." + table,
        "column": column,
        "message": "column " + column + " of " + table + " cannot be changed while the table has rows",
    }


FAKE_DMT_BODY = (
    "import os\n"
    "import shutil\n"
    "import sys\n"
    "cmd = sys.argv[1] if len(sys.argv) > 1 else ''\n"
    "with open(LOG, 'a', encoding='utf-8') as f:\n"
    "    f.write(cmd + '\\n')\n"
    "if cmd == 'plan':\n"
    "    os.makedirs('target', exist_ok=True)\n"
    "    if os.path.exists(REFUSED):\n"
    "        shutil.copyfile(REFUSED, os.path.join('target', 'plan.json'))\n"
    "        if not os.path.exists(KEEP):\n"
    "            os.remove(REFUSED)\n"
    "        code = 2\n"
    "        if os.path.exists(PLAN_EXIT):\n"
    "            with open(PLAN_EXIT, encoding='utf-8') as f:\n"
    "                code = int(f.read().strip())\n"
    "        sys.stderr.write('plan refused\\n')\n"
    "        sys.exit(code)\n"
    "    with open(os.path.join('target', 'plan.json'), 'w', encoding='utf-8') as f:\n"
    "        f.write('{\"steps\": []}')\n"
    "    sys.exit(0)\n"
    "if cmd == 'apply':\n"
    "    if os.path.exists(TEMPLATE) and os.path.exists('profiles.yml'):\n"
    "        with open('profiles.yml', encoding='utf-8') as f:\n"
    "            for line in f:\n"
    "                s = line.strip()\n"
    "                if s.startswith('path:'):\n"
    "                    target_path = s[len('path:'):].strip().strip('\\'').strip('\"')\n"
    "                    shutil.copyfile(TEMPLATE, target_path)\n"
    "                    break\n"
    "    sys.exit(0)\n"
    "if cmd == 'test':\n"
    "    print('Tests: 1 passed, 0 failed, 0 errored')\n"
    "    sys.exit(0)\n"
    "sys.exit(0)\n"
)


class Env:
    pass


def make_env(tmp_path, monkeypatch, target="postgres"):
    env = Env()
    env.tmp = tmp_path
    env.w = tmp_path / "w"
    (env.w / "sources").mkdir(parents=True)
    (env.w / ".factpull").mkdir(parents=True)
    (env.w / "sources" / "t.csv").write_text("id,name,city\n1,a,Oslo\n", encoding="utf-8")
    env.url = "postgresql://factpull@127.0.0.1:" + str(free_port()) + "/factpull"
    duckdb_path = str(tmp_path / "factpull.duckdb")
    toml = (
        "[sources]\n"
        "paths = [\"sources\"]\n"
        "\n"
        "[model]\n"
        "provider = \"none\"\n"
        "\n"
        "[output]\n"
        "target = " + json.dumps(target) + "\n"
        "duckdb_path = " + json.dumps(duckdb_path) + "\n"
        "postgres_url = " + json.dumps(env.url) + "\n"
    )
    (env.w / "factpull.toml").write_text(toml, encoding="utf-8")

    env.log = tmp_path / "dmt.log"
    env.refused = tmp_path / "refused.json"
    env.keep = tmp_path / "keep_refused"
    env.plan_exit = tmp_path / "plan_exit"
    env.template = tmp_path / "template.duckdb"
    env.empty_log = tmp_path / "empty_tables.log"
    env.load_log = tmp_path / "load.log"
    env.build_json = env.w / ".factpull" / "build.json"

    script = (
        "#!" + sys.executable + "\n"
        "LOG = " + repr(str(env.log)) + "\n"
        "REFUSED = " + repr(str(env.refused)) + "\n"
        "KEEP = " + repr(str(env.keep)) + "\n"
        "PLAN_EXIT = " + repr(str(env.plan_exit)) + "\n"
        "TEMPLATE = " + repr(str(env.template)) + "\n"
        + FAKE_DMT_BODY
    )
    dmt = tmp_path / "fake_dmt"
    dmt.write_text(script, encoding="utf-8")
    dmt.chmod(dmt.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    monkeypatch.setenv("FACTPULL_DMT", str(dmt))

    # repo_root defaults to "."; a cwd without gen/ makes dependency loading use the tool root.
    monkeypatch.chdir(tmp_path)

    rl = record_loader_module()
    env.rl = rl
    env.empty_raises = None
    empty_log = env.empty_log
    load_log = env.load_log

    def empty_tables(postgres_url, schema, changed, tables, *, repo_root="."):
        with open(empty_log, "a", encoding="utf-8") as f:
            f.write(json.dumps({"postgres_url": postgres_url, "schema": schema,
                                "changed": list(changed), "tables": list(tables)}) + "\n")
        if env.empty_raises is not None:
            raise env.empty_raises
        return [c for c in changed][:1] or []

    def load(target, duckdb_path, postgres_url, schema, batches, *, repo_root="."):
        with open(load_log, "a", encoding="utf-8") as f:
            f.write(json.dumps({"target": target, "schema": schema}) + "\n")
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


def write_build_json(env):
    env.build_json.write_text(
        json.dumps({"config_sha256": "0" * 64, "factpull": "unknown", "ledger_sha256": "0" * 64},
                   indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )


def reset(env):
    for p in (env.log, env.empty_log, env.load_log, env.refused, env.keep, env.plan_exit):
        if p.exists():
            p.unlink()


def lines_of(path):
    if not path.exists():
        return []
    return [line for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def run_build(env, capsys):
    capsys.readouterr()
    code = build_task.main(["build", "--workspace", str(env.w), "--force"])
    out = capsys.readouterr()
    return code, out.out, out.err


OTHER_FAILURES = [
    {"refusals": [refusal("notes", "x")]},
    {"refusals": [refusal("t", "city", code="E999")]},
    {"refusals": [refusal("t", "city", relation_key="other.t")]},
    {"refusals": []},
    {"steps": []},
]


def test_other_failed_plans_empty_nothing(tmp_path, monkeypatch, capsys):
    env = make_env(tmp_path, monkeypatch)
    for doc in OTHER_FAILURES:
        reset(env)
        write_build_json(env)
        env.refused.write_text(json.dumps(doc), encoding="utf-8")
        code, out, err = run_build(env, capsys)
        assert code == 1, (doc, out, err)
        assert lines_of(env.empty_log) == [], doc
        assert lines_of(env.load_log) == [], doc
        assert lines_of(env.log) == ["compile", "plan"], doc
        assert "Emptied" not in out, doc
        assert "factpull: dmt plan failed (exit 2)" in err, (doc, err)
        assert "the tables are empty" not in err, (doc, err)


def test_plan_exit_1_empties_nothing(tmp_path, monkeypatch, capsys):
    env = make_env(tmp_path, monkeypatch)
    reset(env)
    write_build_json(env)
    env.refused.write_text(json.dumps({"refusals": [refusal("t", "city")]}), encoding="utf-8")
    env.plan_exit.write_text("1", encoding="utf-8")
    code, out, err = run_build(env, capsys)
    assert code == 1, (out, err)
    assert lines_of(env.empty_log) == []


def test_never_plans_a_third_time(tmp_path, monkeypatch, capsys):
    env = make_env(tmp_path, monkeypatch)
    reset(env)
    write_build_json(env)
    env.refused.write_text(json.dumps({"refusals": [refusal("t", "city")]}), encoding="utf-8")
    env.keep.write_text("", encoding="utf-8")
    code, out, err = run_build(env, capsys)
    assert code == 1, (out, err)
    assert lines_of(env.log) == ["compile", "plan", "plan"]
    assert len(lines_of(env.empty_log)) == 1
    err_lines = [line for line in err.splitlines() if line.strip()]
    assert err_lines, err
    assert err_lines[-1] == "factpull: the tables are empty until the next successful build"
    assert not env.build_json.exists()


def test_empty_tables_load_error(tmp_path, monkeypatch, capsys):
    env = make_env(tmp_path, monkeypatch)
    reset(env)
    write_build_json(env)
    env.refused.write_text(json.dumps({"refusals": [refusal("t", "city")]}), encoding="utf-8")
    env.empty_raises = env.rl.LoadError("boom")
    code, out, err = run_build(env, capsys)
    assert code == 1, (out, err)
    assert lines_of(env.log) == ["compile", "plan"]
    assert "factpull: load failed: boom" in err
    assert not env.build_json.exists()


def test_duckdb_target_does_not_replan(tmp_path, monkeypatch, capsys):
    env = make_env(tmp_path, monkeypatch, target="duckdb")
    reset(env)
    write_build_json(env)
    env.refused.write_text(json.dumps({"refusals": [refusal("t", "city")]}), encoding="utf-8")
    code, out, err = run_build(env, capsys)
    assert code == 1, (out, err)
    assert lines_of(env.log) == ["compile", "plan"]
    assert lines_of(env.empty_log) == []