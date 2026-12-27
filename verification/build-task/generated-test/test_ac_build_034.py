# hotdocs-criterion: sha256:33f5089eeb1324ed170e427f173515a7aa4d096c24b9573295d58183c5dca5d4
import importlib.util
import json
import os
import sys
from pathlib import Path

import pytest

import build_task


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def find_gen():
    here = Path(build_task.__file__).resolve()
    for p in here.parents:
        if p.name == "gen":
            return p
    candidates = [Path.cwd() / "gen"]
    for p in here.parents:
        candidates.append(p / "gen")
    for entry in sys.path:
        try:
            candidates.append(Path(entry).resolve() / "gen")
        except Exception:
            pass
    for c in candidates:
        if (c / "correction-ledger").is_dir():
            return c
    raise RuntimeError("no gen directory found")


def dep(slug):
    gen = find_gen()
    module_name = slug.replace("-", "_")
    base = gen / slug
    flat = base / (module_name + ".py")
    path = flat if flat.is_file() else base / module_name / "__init__.py"
    existing = sys.modules.get(module_name)
    if existing is not None and getattr(existing, "__file__", None):
        if os.path.realpath(existing.__file__) == os.path.realpath(str(path)):
            return existing
    return load_module(str(path), module_name)


def duck_type(t):
    base = t.split("(")[0].strip().lower()
    if base == "string" or base == "json":
        return "VARCHAR"
    if base == "decimal":
        return t.upper()
    return {
        "integer": "INTEGER",
        "bigint": "BIGINT",
        "smallint": "SMALLINT",
        "boolean": "BOOLEAN",
        "date": "DATE",
        "timestamp_tz": "TIMESTAMPTZ",
        "timestamp": "TIMESTAMP",
        "float32": "FLOAT",
        "float64": "DOUBLE",
    }.get(base, "VARCHAR")


def qi(name):
    return '"' + str(name).replace('"', '""') + '"'


def make_workspace(tmp_path):
    w = tmp_path / "w"
    (w / "sources").mkdir(parents=True)
    duckdb_path = tmp_path / "out" / "factpull.duckdb"
    duckdb_path.parent.mkdir(parents=True)
    toml = (
        "[sources]\n"
        "paths = [\"sources\"]\n"
        "\n"
        "[model]\n"
        "provider = \"none\"\n"
        "\n"
        "[output]\n"
        "duckdb_path = " + json.dumps(str(duckdb_path)) + "\n"
    )
    (w / "factpull.toml").write_text(toml, encoding="utf-8")
    (w / "sources" / "standup.vtt").write_text(
        "WEBVTT\n\n00:00:01.000 --> 00:00:04.000\n<v Liam>We ship Friday.\n",
        encoding="utf-8",
    )
    source_id = "sources/standup.vtt"
    ledger = w / ".factpull" / "ledger"
    ledger.mkdir(parents=True)
    record = {
        "correction_id": "x1",
        "at": "2026-12-26T10:00:00Z",
        "action": "corrected",
        "actor": "person:liam",
        "note": "n",
        "verb": "source_wrong",
        "value": "1000",
        "target": {
            "kind": "statement",
            "source_id": source_id,
            "message_id": None,
            "quote": "We ship Friday.",
            "stated_value": "10,000",
            "entity_name": "Alder",
            "attribute": "value",
            "entity_type": None,
        },
    }
    (ledger / "corrections.jsonl").write_text(
        json.dumps(record, ensure_ascii=False, sort_keys=True) + "\n", encoding="utf-8"
    )
    return w, source_id, duckdb_path


def make_dmt(tmp_path):
    import duckdb

    template = tmp_path / "template.duckdb"
    duckdb.connect(str(template)).close()
    log = tmp_path / "dmt.log"
    script = tmp_path / "fake_dmt"
    src = (
        "#!" + sys.executable + "\n"
        "import os, shutil, sys\n"
        "log = " + repr(str(log)) + "\n"
        "tmpl = " + repr(str(template)) + "\n"
        "cmd = sys.argv[1] if len(sys.argv) > 1 else ''\n"
        "with open(log, 'a') as f:\n"
        "    f.write(cmd + '\\n')\n"
        "if cmd == 'apply' and os.path.exists(tmpl):\n"
        "    path = None\n"
        "    with open('profiles.yml', encoding='utf-8') as f:\n"
        "        for line in f:\n"
        "            s = line.strip()\n"
        "            if s.startswith('path:'):\n"
        "                path = s[5:].strip().strip(\"'\\\"\")\n"
        "    if path:\n"
        "        shutil.copyfile(tmpl, path)\n"
        "if cmd == 'test':\n"
        "    print('Tests: 1 passed, 0 failed, 0 errored')\n"
        "sys.exit(0)\n"
    )
    script.write_text(src, encoding="utf-8")
    script.chmod(0o755)
    return script


MESSAGE = "correction x1 doesn't cover another reading of the same sentence: M. Run: C"


@pytest.mark.parametrize("with_message", [True, False], ids=["stub_returns_message", "stub_returns_empty"])
def test_ac_build_034(tmp_path, monkeypatch, capsys, with_message):
    import duckdb

    stub_result = [{"message": MESSAGE}] if with_message else []

    w, source_id, duckdb_path = make_workspace(tmp_path)
    script = make_dmt(tmp_path)
    monkeypatch.setenv("FACTPULL_DMT", str(script))
    monkeypatch.chdir(tmp_path)

    correction_ledger = dep("correction-ledger")
    record_loader = dep("record-loader")

    call_log = tmp_path / "uncovered.log"

    def fake_uncovered(ledger_dir, observations, current, *, repo_root="."):
        entry = {
            "ledger_dir": str(ledger_dir),
            "observations_is_list": isinstance(observations, list),
            "current_is_dict": isinstance(current, dict),
            "current_keys": sorted(current.keys()) if isinstance(current, dict) else None,
        }
        with open(str(call_log), "a", encoding="utf-8") as f:
            f.write(json.dumps(entry) + "\n")
        return [dict(d) for d in stub_result]

    monkeypatch.setattr(correction_ledger, "uncovered", fake_uncovered)

    real_load = record_loader.load

    def creating_load(target, duckdb_path_arg, postgres_url, schema, batches, *, repo_root="."):
        # Create every batch's table, the way dmt apply would from the model.
        if target == "duckdb":
            con = duckdb.connect(str(duckdb_path_arg))
            try:
                con.execute("CREATE SCHEMA IF NOT EXISTS " + qi(schema))
                for b in batches:
                    cols = field(b, "columns")
                    types = field(b, "types")
                    defs = ", ".join(qi(c) + " " + duck_type(t) for c, t in zip(cols, types))
                    con.execute(
                        "CREATE TABLE IF NOT EXISTS " + qi(schema) + "." + qi(field(b, "entity"))
                        + " (" + defs + ")"
                    )
            finally:
                con.close()
        return real_load(target, duckdb_path_arg, postgres_url, schema, batches, repo_root=repo_root)

    monkeypatch.setattr(record_loader, "load", creating_load)

    rc = build_task.main(["build", "--workspace", str(w)])
    out = capsys.readouterr().out
    lines = out.splitlines()

    assert rc == 0, out

    assert call_log.exists(), out
    calls = [json.loads(l) for l in call_log.read_text(encoding="utf-8").splitlines() if l.strip()]
    assert len(calls) == 1
    call = calls[0]
    assert os.path.realpath(call["ledger_dir"]) == os.path.realpath(str(w / ".factpull" / "ledger"))
    assert call["observations_is_list"] is True
    assert call["current_is_dict"] is True
    assert source_id in call["current_keys"]

    header = "Corrections: 0 applied, 1 not applied, 0 disputed"
    assert header in lines, out
    i = lines.index(header)
    assert lines[i + 1] == "  x1 " + source_id + ": statement_gone", out

    if with_message:
        assert len(lines) > i + 2, out
        assert lines[i + 2] == "  " + MESSAGE, out
    else:
        assert not any("doesn't cover" in line for line in lines), out