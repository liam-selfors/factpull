# hotdocs-criterion: sha256:272db9b166eb7a23efe8c992f117eb467cc8cfc3414cac3c6e1ccb8cbdb8ebc6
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


def _gen_dir():
    for p in Path(build_task.__file__).resolve().parents:
        if p.name == "gen" and p.is_dir():
            return p
    cwd_gen = Path.cwd() / "gen"
    if cwd_gen.is_dir():
        return cwd_gen.resolve()
    pytest.fail("no gen directory found above build_task or in the current directory")


def _repo_root():
    return str(_gen_dir().parent)


def _record_loader():
    base = _gen_dir() / "record-loader"
    path = base / "record_loader.py"
    if not path.is_file():
        path = base / "record_loader" / "__init__.py"
    path = path.resolve()
    existing = sys.modules.get("record_loader")
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and Path(existing_file).resolve() == path:
            return existing
    return load_module(str(path), "record_loader")


def _free_port():
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    return port


DMT_BODY = (
    "cmd = sys.argv[1] if len(sys.argv) > 1 else ''\n"
    "with open(LOG, 'a', encoding='utf-8') as f:\n"
    "    f.write(cmd + '\\n')\n"
    "if cmd == 'apply' and os.path.exists(TEMPLATE):\n"
    "    dest = None\n"
    "    if os.path.exists('profiles.yml'):\n"
    "        with open('profiles.yml', encoding='utf-8') as pf:\n"
    "            for line in pf:\n"
    "                s = line.strip()\n"
    "                if s.startswith('path:'):\n"
    "                    dest = s[5:].strip().strip(\"'\").strip('\"')\n"
    "    if dest:\n"
    "        shutil.copyfile(TEMPLATE, dest)\n"
    "if cmd == 'plan':\n"
    "    os.makedirs('target', exist_ok=True)\n"
    "    if os.path.exists(REFUSED):\n"
    "        shutil.copyfile(REFUSED, os.path.join('target', 'plan.json'))\n"
    "        os.remove(REFUSED)\n"
    "        sys.exit(2)\n"
    "    with open(os.path.join('target', 'plan.json'), 'w', encoding='utf-8') as f:\n"
    "        f.write('{\"steps\": []}')\n"
    "    sys.exit(0)\n"
    "if cmd == 'test':\n"
    "    print('Tests: 1 passed, 0 failed, 0 errored')\n"
    "sys.exit(0)\n"
)


def _write_dmt(tmp_path):
    log = tmp_path / "dmt.log"
    script = tmp_path / "fake_dmt"
    src = (
        "#!" + sys.executable + "\n"
        "import os\n"
        "import shutil\n"
        "import sys\n"
        "LOG = " + repr(str(log)) + "\n"
        "REFUSED = " + repr(str(tmp_path / "refused.json")) + "\n"
        "TEMPLATE = " + repr(str(tmp_path / "template.duckdb")) + "\n"
        + DMT_BODY
    )
    script.write_text(src, encoding="utf-8")
    script.chmod(script.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return script, log


SHAPES = [
    ("new_column_no_blanks", {"t.csv": "id,name,city\n1,a,Oslo\n"}, [("t", "city"), ("t", "name")], "t"),
    ("generated_key_needed", {"t.csv": "id,name\n1,a\n1,b\n"}, [("t", "t_key")], "t"),
    ("renamed_column", {"t.csv": "id,w\n1,abc\n"}, [("t", "w")], "t"),
    (
        "new_relationship",
        {"orders.csv": "order_id,customer_id\n10,1\n", "customers.csv": "customer_id,name\n1,a\n"},
        [("orders", "customer_id")],
        "orders",
    ),
]


def _setup(tmp_path, monkeypatch, files, refusals, empty_result):
    script, dmt_log = _write_dmt(tmp_path)
    monkeypatch.setenv("FACTPULL_DMT", str(script))
    monkeypatch.delenv("FACTPULL_PG_PASSWORD", raising=False)

    w = tmp_path / "w"
    (w / "sources").mkdir(parents=True)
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
        "target = \"postgres\"\n"
        "duckdb_path = " + json.dumps(str(tmp_path / "factpull.duckdb")) + "\n"
        "postgres_url = " + json.dumps(url) + "\n"
    )
    (w / "factpull.toml").write_text(toml, encoding="utf-8")
    for name, text in files.items():
        (w / "sources" / name).write_bytes(text.encode("utf-8"))

    (w / ".factpull").mkdir()
    (w / ".factpull" / "build.json").write_text(
        json.dumps({"config_sha256": "x", "factpull": "x", "ledger_sha256": "x"}) + "\n",
        encoding="utf-8",
    )

    refused = {
        "refusals": [
            {"code": "E501", "relation_key": "public." + table, "column": column}
            for table, column in refusals
        ]
    }
    (tmp_path / "refused.json").write_text(json.dumps(refused), encoding="utf-8")

    calls_log = tmp_path / "calls.log"

    def empty_tables(postgres_url, schema, changed, tables, *, repo_root="."):
        with open(calls_log, "a", encoding="utf-8") as f:
            f.write(json.dumps({
                "fn": "empty_tables",
                "schema": schema,
                "changed": list(changed),
                "tables": list(tables),
            }) + "\n")
        if empty_result == "sorted":
            return sorted(changed)
        return []

    def load(target, duckdb_path, postgres_url, schema, batches, *, repo_root="."):
        counts = {}
        for b in batches:
            counts[field(b, "entity")] = len(list(field(b, "rows")))
        counts["factpull_provenance"] = 0
        with open(calls_log, "a", encoding="utf-8") as f:
            f.write(json.dumps({"fn": "load", "schema": schema}) + "\n")
        return counts

    rl = _record_loader()
    monkeypatch.setattr(rl, "empty_tables", empty_tables)
    monkeypatch.setattr(rl, "load", load)
    return w, dmt_log, calls_log


def _calls(calls_log):
    if not calls_log.exists():
        return []
    return [json.loads(line) for line in calls_log.read_text(encoding="utf-8").splitlines() if line.strip()]


@pytest.mark.parametrize("label,files,refusals,table", SHAPES, ids=[s[0] for s in SHAPES])
def test_replan_after_e501_refusal(tmp_path, monkeypatch, capsys, label, files, refusals, table):
    w, dmt_log, calls_log = _setup(tmp_path, monkeypatch, files, refusals, "sorted")

    code = build_task.main(["build", "--workspace", str(w), "--force"], repo_root=_repo_root())
    captured = capsys.readouterr()
    out = captured.out

    assert code == 0, out + captured.err
    assert dmt_log.read_text(encoding="utf-8").splitlines() == ["compile", "plan", "plan", "apply", "test"]

    calls = _calls(calls_log)
    assert [c["fn"] for c in calls] == ["empty_tables", "load"]
    et = calls[0]
    assert et["schema"] == "public"
    assert et["changed"] == [table]
    assert table in et["tables"]

    line = "Emptied 1 table(s) to apply the new model: " + table
    assert line in out
    assert "Build complete" in out
    assert out.index(line) < out.index("Build complete")
    assert (w / ".factpull" / "build.json").exists()


def test_no_emptied_line_when_empty_tables_returns_nothing(tmp_path, monkeypatch, capsys):
    label, files, refusals, table = SHAPES[0]
    w, dmt_log, calls_log = _setup(tmp_path, monkeypatch, files, refusals, "none")

    code = build_task.main(["build", "--workspace", str(w), "--force"], repo_root=_repo_root())
    captured = capsys.readouterr()
    out = captured.out

    assert code == 0, out + captured.err
    assert "Emptied" not in out