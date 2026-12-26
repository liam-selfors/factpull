# hotdocs-criterion: sha256:027c86a3637c8e25ea1f3eedc19375a76449118af498b7216236b0193036641e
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


def record_loader_module():
    gen = next(p for p in Path(build_task.__file__).resolve().parents if p.name == "gen")
    base = gen / "record-loader"
    if (base / "record_loader.py").is_file():
        path = base / "record_loader.py"
    else:
        path = base / "record_loader" / "__init__.py"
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


def write_fake_dmt(tmp_path):
    lines = [
        "#!" + sys.executable,
        "import os",
        "import shutil",
        "import sys",
        "TMP = " + repr(str(tmp_path)),
        "arg = sys.argv[1] if len(sys.argv) > 1 else ''",
        "with open(os.path.join(TMP, 'dmt.log'), 'a', encoding='utf-8') as f:",
        "    f.write(arg + '\\n')",
        "if arg == 'plan':",
        "    os.makedirs('target', exist_ok=True)",
        "    refused = os.path.join(TMP, 'refused.json')",
        "    if os.path.exists(refused):",
        "        shutil.copyfile(refused, os.path.join('target', 'plan.json'))",
        "        if not os.path.exists(os.path.join(TMP, 'keep_refused')):",
        "            os.remove(refused)",
        "        code = 2",
        "        exit_file = os.path.join(TMP, 'plan_exit')",
        "        if os.path.exists(exit_file):",
        "            with open(exit_file, encoding='utf-8') as f:",
        "                code = int(f.read().strip())",
        "        sys.exit(code)",
        "    with open(os.path.join('target', 'plan.json'), 'w', encoding='utf-8') as f:",
        "        f.write('{\"steps\": []}')",
        "    sys.exit(0)",
        "if arg == 'apply':",
        "    template = os.path.join(TMP, 'template.duckdb')",
        "    if os.path.exists(template) and os.path.exists('profiles.yml'):",
        "        with open('profiles.yml', encoding='utf-8') as f:",
        "            for line in f:",
        "                s = line.strip()",
        "                if s.startswith('path:'):",
        "                    p = s[5:].strip().strip(\"'\").strip('\"')",
        "                    shutil.copyfile(template, p)",
        "                    break",
        "    sys.exit(0)",
        "if arg == 'test':",
        "    print('Tests: 1 passed, 0 failed, 0 errored')",
        "sys.exit(0)",
    ]
    path = tmp_path / "fake_dmt.py"
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    path.chmod(path.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return path


def make_workspace(tmp_path, target):
    w = tmp_path / "ws"
    (w / "sources").mkdir(parents=True)
    (w / "sources" / "t.csv").write_text("id,name,city\n1,a,Oslo\n", encoding="utf-8")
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
    (w / "factpull.toml").write_text(toml, encoding="utf-8")
    return w, url


def install_stubs(monkeypatch, tmp_path, raise_load_error=False):
    rl = record_loader_module()
    calls = tmp_path / "calls.log"

    def empty_tables(postgres_url, schema, changed, tables, *, repo_root="."):
        with open(calls, "a", encoding="utf-8") as f:
            f.write(json.dumps({"fn": "empty_tables", "postgres_url": postgres_url, "schema": schema,
                                "changed": list(changed), "tables": list(tables)}) + "\n")
        if raise_load_error:
            raise rl.LoadError("boom")
        return ["t"]

    def load(target, duckdb_path, postgres_url, schema, batches, *, repo_root="."):
        with open(calls, "a", encoding="utf-8") as f:
            f.write(json.dumps({"fn": "load", "target": target, "schema": schema}) + "\n")
        result = {}
        provenance = 0
        for b in batches:
            result[field(b, "entity")] = len(field(b, "rows"))
            for _ in field(b, "provenance"):
                provenance += 1
        result["factpull_provenance"] = provenance
        return result

    monkeypatch.setattr(rl, "empty_tables", empty_tables)
    monkeypatch.setattr(rl, "load", load)
    return rl


def setup(tmp_path, monkeypatch, target="postgres", raise_load_error=False):
    w, url = make_workspace(tmp_path, target)
    dmt = write_fake_dmt(tmp_path)
    monkeypatch.setenv("FACTPULL_DMT", str(dmt))
    monkeypatch.chdir(tmp_path)
    install_stubs(monkeypatch, tmp_path, raise_load_error=raise_load_error)
    return w, url


def build_json_path(w):
    return w / ".factpull" / "build.json"


def run_build(tmp_path, w, capsys, refused):
    for name in ("dmt.log", "calls.log"):
        p = tmp_path / name
        if p.exists():
            p.unlink()
    bj = build_json_path(w)
    bj.parent.mkdir(parents=True, exist_ok=True)
    bj.write_text(json.dumps({"config_sha256": "0" * 64, "factpull": "unknown",
                              "ledger_sha256": "0" * 64}, indent=2, sort_keys=True) + "\n",
                  encoding="utf-8")
    (tmp_path / "refused.json").write_text(json.dumps(refused), encoding="utf-8")
    capsys.readouterr()
    code = build_task.main(["build", "--workspace", str(w), "--force"])
    out, err = capsys.readouterr()
    return code, out, err


def dmt_log(tmp_path):
    p = tmp_path / "dmt.log"
    if not p.exists():
        return []
    return [line for line in p.read_text(encoding="utf-8").splitlines() if line]


def calls(tmp_path, fn):
    p = tmp_path / "calls.log"
    if not p.exists():
        return []
    result = []
    for line in p.read_text(encoding="utf-8").splitlines():
        if line:
            rec = json.loads(line)
            if rec["fn"] == fn:
                result.append(rec)
    return result


def refusal(table, column, code="E501", relation_key=None):
    return {"code": code,
            "relation_key": relation_key if relation_key is not None else "public." + table,
            "column": column,
            "message": "column " + column + " of " + table + " cannot be changed while it holds rows"}


FAILING_PLANS = [
    pytest.param({"refusals": [refusal("notes", "x")]}, id="table-not-in-model"),
    pytest.param({"refusals": [refusal("t", "city", code="E999")]}, id="other-code"),
    pytest.param({"refusals": [refusal("t", "city", relation_key="other.t")]}, id="other-schema"),
    pytest.param({"refusals": []}, id="empty-refusals"),
    pytest.param({"steps": []}, id="no-refusals-key"),
]


@pytest.mark.parametrize("refused", FAILING_PLANS)
def test_other_refused_plans_empty_nothing(tmp_path, monkeypatch, capsys, refused):
    w, _ = setup(tmp_path, monkeypatch)
    code, out, err = run_build(tmp_path, w, capsys, refused)
    assert code == 1
    assert calls(tmp_path, "empty_tables") == []
    assert calls(tmp_path, "load") == []
    assert dmt_log(tmp_path) == ["compile", "plan"]
    assert "Emptied" not in out
    assert "factpull: dmt plan failed (exit 2)" in err
    assert "the tables are empty" not in err


def test_plan_exit_1_with_refusals_empties_nothing(tmp_path, monkeypatch, capsys):
    w, _ = setup(tmp_path, monkeypatch)
    (tmp_path / "plan_exit").write_text("1\n", encoding="utf-8")
    code, out, err = run_build(tmp_path, w, capsys, {"refusals": [refusal("t", "city")]})
    assert code == 1
    assert calls(tmp_path, "empty_tables") == []


def test_never_plans_a_third_time(tmp_path, monkeypatch, capsys):
    w, url = setup(tmp_path, monkeypatch)
    (tmp_path / "keep_refused").write_text("", encoding="utf-8")
    code, out, err = run_build(tmp_path, w, capsys, {"refusals": [refusal("t", "city")]})
    assert code == 1
    assert dmt_log(tmp_path) == ["compile", "plan", "plan"]
    et = calls(tmp_path, "empty_tables")
    assert len(et) == 1
    assert et[0]["schema"] == "public"
    assert et[0]["changed"] == ["t"]
    assert "t" in et[0]["tables"]
    lines = [line for line in err.splitlines() if line.strip()]
    assert lines
    assert lines[-1] == "factpull: the tables are empty until the next successful build"
    assert not build_json_path(w).exists()


def test_empty_tables_load_error(tmp_path, monkeypatch, capsys):
    w, _ = setup(tmp_path, monkeypatch, raise_load_error=True)
    code, out, err = run_build(tmp_path, w, capsys, {"refusals": [refusal("t", "city")]})
    assert code == 1
    assert dmt_log(tmp_path) == ["compile", "plan"]
    assert "factpull: load failed: boom" in err
    assert not build_json_path(w).exists()


def test_duckdb_target_does_not_replan(tmp_path, monkeypatch, capsys):
    w, _ = setup(tmp_path, monkeypatch, target="duckdb")
    code, out, err = run_build(tmp_path, w, capsys, {"refusals": [refusal("t", "city")]})
    assert code == 1
    assert dmt_log(tmp_path) == ["compile", "plan"]
    assert calls(tmp_path, "empty_tables") == []