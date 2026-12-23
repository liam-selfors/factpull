# hotdocs-criterion: sha256:fcba7f754802e78d71cf8e6d011f3d44ca145896a7e827e4cecd31156e311927
"""AC-BUILD-019: postgres replan after E501 refusals (R-BUILD-007)."""

import importlib.util
import json
import os
import socket
import stat
import sys
from pathlib import Path

import build_task


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _record_loader_module():
    local = Path(".") / "gen" / "record-loader"
    if local.is_dir():
        base = local
    else:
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


def _write_fake_dmt(tmp_path):
    here = str(tmp_path)
    src = (
        "#!" + sys.executable + "\n"
        "import os, sys, shutil\n"
        "here = " + repr(here) + "\n"
        "cmd = sys.argv[1] if len(sys.argv) > 1 else ''\n"
        "with open(os.path.join(here, 'dmt.log'), 'a') as f:\n"
        "    f.write(cmd + '\\n')\n"
        "if cmd == 'apply':\n"
        "    tpl = os.path.join(here, 'template.duckdb')\n"
        "    if os.path.exists(tpl) and os.path.exists('profiles.yml'):\n"
        "        with open('profiles.yml') as pf:\n"
        "            for line in pf:\n"
        "                s = line.strip()\n"
        "                if s.startswith('path:'):\n"
        "                    p = s[len('path:'):].strip().strip(chr(39)).strip(chr(34))\n"
        "                    shutil.copyfile(tpl, p)\n"
        "                    break\n"
        "    sys.exit(0)\n"
        "if cmd == 'plan':\n"
        "    os.makedirs('target', exist_ok=True)\n"
        "    ref = os.path.join(here, 'refused.json')\n"
        "    if os.path.exists(ref):\n"
        "        shutil.copyfile(ref, os.path.join('target', 'plan.json'))\n"
        "        if not os.path.exists(os.path.join(here, 'keep_refused')):\n"
        "            os.remove(ref)\n"
        "        code = 2\n"
        "        ef = os.path.join(here, 'plan_exit')\n"
        "        if os.path.exists(ef):\n"
        "            with open(ef) as e:\n"
        "                code = int(e.read().strip())\n"
        "        sys.exit(code)\n"
        "    with open(os.path.join('target', 'plan.json'), 'w') as f:\n"
        "        f.write('{\"steps\": []}')\n"
        "    sys.exit(0)\n"
        "if cmd == 'test':\n"
        "    print('Tests: 1 passed, 0 failed, 0 errored')\n"
        "    sys.exit(0)\n"
        "sys.exit(0)\n"
    )
    path = tmp_path / "fake_dmt.py"
    path.write_text(src, encoding="utf-8")
    path.chmod(path.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return str(path)


def _setup(tmp_path, monkeypatch, target="postgres"):
    ws = tmp_path / "ws"
    (ws / "sources").mkdir(parents=True)
    (ws / ".factpull").mkdir()
    (ws / "sources" / "t.csv").write_text("id,name,city\n1,a,Oslo\n", encoding="utf-8")
    url = "postgresql://factpull@127.0.0.1:" + str(_free_port()) + "/factpull"
    toml = (
        "[sources]\n"
        "paths = [\"sources\"]\n"
        "\n"
        "[model]\n"
        "provider = \"none\"\n"
        "\n"
        "[output]\n"
        "target = " + json.dumps(target) + "\n"
        "duckdb_path = " + json.dumps(str(tmp_path / "factpull.duckdb")) + "\n"
        "postgres_url = " + json.dumps(url) + "\n"
    )
    (ws / "factpull.toml").write_text(toml, encoding="utf-8")

    dmt = _write_fake_dmt(tmp_path)
    monkeypatch.setenv("FACTPULL_DMT", dmt)

    rl = _record_loader_module()
    calls = tmp_path / "calls.log"
    calls_path = str(calls)
    state = {"raise": None}

    def empty_tables(postgres_url, schema, changed, tables, *, repo_root="."):
        with open(calls_path, "a", encoding="utf-8") as f:
            f.write("empty_tables " + json.dumps([postgres_url, schema, list(changed), list(tables)]) + "\n")
        if state["raise"] is not None:
            raise state["raise"]
        return sorted(set(changed))

    def load(target, duckdb_path, postgres_url, schema, batches, *, repo_root="."):
        with open(calls_path, "a", encoding="utf-8") as f:
            f.write("load\n")
        counts = {}
        for b in batches:
            counts[field(b, "entity")] = len(field(b, "rows"))
        counts["factpull_provenance"] = 0
        return counts

    monkeypatch.setattr(rl, "empty_tables", empty_tables)
    monkeypatch.setattr(rl, "load", load)
    return ws, rl, state


def _prepare_run(tmp_path, ws, refused):
    for name in ("dmt.log", "calls.log"):
        p = tmp_path / name
        if p.exists():
            p.unlink()
    (tmp_path / "refused.json").write_text(json.dumps(refused), encoding="utf-8")
    (ws / ".factpull" / "build.json").write_text(
        json.dumps({"config_sha256": "0" * 64, "factpull": "x", "ledger_sha256": "0" * 64}, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )


def _dmt_log(tmp_path):
    p = tmp_path / "dmt.log"
    if not p.exists():
        return []
    return [l for l in p.read_text(encoding="utf-8").splitlines() if l.strip()]


def _calls(tmp_path, kind):
    p = tmp_path / "calls.log"
    if not p.exists():
        return []
    return [l for l in p.read_text(encoding="utf-8").splitlines() if l.split(" ", 1)[0] == kind]


def _refusal(table, column, code="E501", relation_key=None):
    return {
        "code": code,
        "relation_key": relation_key if relation_key is not None else "public." + table,
        "column": column,
        "message": "column " + column + " of " + table + " would change",
    }


def _run(ws):
    return build_task.main(["build", "--workspace", str(ws), "--force"])


def test_other_failed_plans_empty_nothing(tmp_path, monkeypatch, capsys):
    ws, rl, state = _setup(tmp_path, monkeypatch)
    variants = [
        {"refusals": [_refusal("notes", "x")]},
        {"refusals": [_refusal("t", "city", code="E999")]},
        {"refusals": [_refusal("t", "city", relation_key="other.t")]},
        {"refusals": []},
        {"steps": []},
    ]
    for refused in variants:
        _prepare_run(tmp_path, ws, refused)
        capsys.readouterr()
        rc = _run(ws)
        out, err = capsys.readouterr()
        assert rc == 1, (refused, out, err)
        assert _calls(tmp_path, "empty_tables") == [], refused
        assert _calls(tmp_path, "load") == [], refused
        assert _dmt_log(tmp_path) == ["compile", "plan"], refused
        assert "Emptied" not in out, refused
        assert "factpull: dmt plan failed (exit 2)" in err, (refused, err)
        assert "the tables are empty" not in err, (refused, err)


def test_plan_exit_1_empties_nothing(tmp_path, monkeypatch, capsys):
    ws, rl, state = _setup(tmp_path, monkeypatch)
    _prepare_run(tmp_path, ws, {"refusals": [_refusal("t", "city")]})
    (tmp_path / "plan_exit").write_text("1", encoding="utf-8")
    rc = _run(ws)
    out, err = capsys.readouterr()
    assert rc == 1, (out, err)
    assert _calls(tmp_path, "empty_tables") == []


def test_refused_every_plan_never_plans_a_third_time(tmp_path, monkeypatch, capsys):
    ws, rl, state = _setup(tmp_path, monkeypatch)
    _prepare_run(tmp_path, ws, {"refusals": [_refusal("t", "city")]})
    (tmp_path / "keep_refused").write_text("1", encoding="utf-8")
    rc = _run(ws)
    out, err = capsys.readouterr()
    assert rc == 1, (out, err)
    assert _dmt_log(tmp_path) == ["compile", "plan", "plan"]
    assert len(_calls(tmp_path, "empty_tables")) == 1
    lines = [l for l in err.splitlines() if l.strip()]
    assert lines, err
    assert lines[-1] == "factpull: the tables are empty until the next successful build"
    assert not (ws / ".factpull" / "build.json").exists()


def test_empty_tables_load_error(tmp_path, monkeypatch, capsys):
    ws, rl, state = _setup(tmp_path, monkeypatch)
    state["raise"] = rl.LoadError("boom")
    _prepare_run(tmp_path, ws, {"refusals": [_refusal("t", "city")]})
    rc = _run(ws)
    out, err = capsys.readouterr()
    assert rc == 1, (out, err)
    assert _dmt_log(tmp_path) == ["compile", "plan"]
    assert "factpull: load failed: boom" in err
    assert not (ws / ".factpull" / "build.json").exists()


def test_duckdb_target_does_not_replan(tmp_path, monkeypatch, capsys):
    ws, rl, state = _setup(tmp_path, monkeypatch, target="duckdb")
    _prepare_run(tmp_path, ws, {"refusals": [_refusal("t", "city")]})
    rc = _run(ws)
    out, err = capsys.readouterr()
    assert rc == 1, (out, err)
    assert _dmt_log(tmp_path) == ["compile", "plan"]
    assert _calls(tmp_path, "empty_tables") == []