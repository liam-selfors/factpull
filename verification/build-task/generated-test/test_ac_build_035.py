# hotdocs-criterion: sha256:51d186062c9e26b07cc63a3d0535cd1c752fb98cd19f588d4dedb6fa1b2acd8a
import hashlib
import importlib.util
import json
import os
import re
import stat
import sys
import types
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


def gen_dir():
    for p in Path(build_task.__file__).resolve().parents:
        if p.name == "gen":
            return p
    cand = Path(os.getcwd()).resolve() / "gen"
    return cand


def tool_root():
    return str(gen_dir().parent)


def dep_module(slug):
    name = slug.replace("-", "_")
    base = gen_dir() / slug
    path = base / (name + ".py")
    if not path.is_file():
        path = base / name / "__init__.py"
    existing = sys.modules.get(name)
    if existing is not None:
        f = getattr(existing, "__file__", None)
        if f and Path(f).resolve() == path.resolve():
            return existing
    return load_module(str(path), name)


def write_fake_dmt(tmp_path):
    log = str(tmp_path / "dmt.log")
    template = str(tmp_path / "template.duckdb")
    script = tmp_path / "fake_dmt.py"
    src = (
        "#!" + sys.executable + "\n"
        "import os\n"
        "import shutil\n"
        "import sys\n"
        "LOG = " + repr(log) + "\n"
        "TEMPLATE = " + repr(template) + "\n"
        "arg = sys.argv[1] if len(sys.argv) > 1 else ''\n"
        "with open(LOG, 'a') as f:\n"
        "    f.write(arg + '\\n')\n"
        "if arg == 'apply' and os.path.exists(TEMPLATE):\n"
        "    target = None\n"
        "    with open('profiles.yml', encoding='utf-8') as f:\n"
        "        for line in f:\n"
        "            s = line.strip()\n"
        "            if s.startswith('path:'):\n"
        "                target = s[len('path:'):].strip().strip('\\'\"')\n"
        "    if target:\n"
        "        shutil.copyfile(TEMPLATE, target)\n"
        "if arg == 'test':\n"
        "    print('Tests: 1 passed, 0 failed, 0 errored')\n"
        "sys.exit(0)\n"
    )
    script.write_text(src, encoding="utf-8")
    script.chmod(script.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return str(script), log


def make_workspace(ws, duckdb_path):
    ws.mkdir(parents=True)
    (ws / "sources").mkdir()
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
    (ws / "factpull.toml").write_text(toml, encoding="utf-8")


def duck_type(t):
    t = str(t).strip()
    low = t.lower()
    if low.startswith("string"):
        return "VARCHAR"
    if low.startswith("decimal"):
        return "DECIMAL" + t[len("decimal"):]
    mapping = {
        "bigint": "BIGINT",
        "integer": "INTEGER",
        "smallint": "SMALLINT",
        "boolean": "BOOLEAN",
        "date": "DATE",
        "timestamp_tz": "TIMESTAMPTZ",
        "timestamp": "TIMESTAMP",
        "json": "VARCHAR",
        "float64": "DOUBLE",
        "float32": "REAL",
    }
    return mapping.get(low, "VARCHAR")


def create_table(con, entity_type):
    name = field(entity_type, "name")
    cols = []
    for f in field(entity_type, "fields"):
        cols.append('"' + field(f, "name") + '" ' + duck_type(field(f, "type")))
    con.execute('CREATE TABLE "main"."' + name + '" (' + ", ".join(cols) + ")")


def test_unreadable_corrections_ledger_returns_3_without_dmt(tmp_path, monkeypatch, capsys):
    dmt, log = write_fake_dmt(tmp_path)
    monkeypatch.setenv("FACTPULL_DMT", dmt)
    ws = tmp_path / "w"
    make_workspace(ws, tmp_path / "factpull.duckdb")
    (ws / "sources" / "forecast.csv").write_text("contract_id,value\nALD-1,10000\n", encoding="utf-8")
    ledger = ws / ".factpull" / "ledger"
    ledger.mkdir(parents=True)
    (ledger / "corrections.jsonl").write_text("[1, 2]\n", encoding="utf-8")

    code = build_task.main(["build", "--workspace", str(ws)], repo_root=tool_root())
    captured = capsys.readouterr()

    assert code == 3, captured.out + "\n" + captured.err
    lines = captured.err.splitlines()
    assert len(lines) == 1, captured.err
    line = lines[0]
    assert line.startswith("factpull: ")
    assert "corrections.jsonl" in line
    assert re.search(r"line 1(?!\d)", line) or re.search(r"corrections\.jsonl:1(?!\d)", line), line
    assert not os.path.exists(log) or open(log, encoding="utf-8").read().strip() == ""


def test_statement_correction_reason_line_follows_corrections_line(tmp_path, monkeypatch, capsys):
    import duckdb

    root = tool_root()
    dmt, log = write_fake_dmt(tmp_path)
    monkeypatch.setenv("FACTPULL_DMT", dmt)
    ws = tmp_path / "w2"
    make_workspace(ws, tmp_path / "factpull.duckdb")
    vtt_text = "WEBVTT\n\n00:00:01.000 --> 00:00:02.000\n<v Ada>We ship Friday.\n"
    vtt = ws / "sources" / "standup.vtt"
    vtt.write_text(vtt_text, encoding="utf-8")

    record = {
        "correction_id": "x1",
        "at": "2026-12-26T10:00:00Z",
        "action": "corrected",
        "actor": "person:ann",
        "note": "n",
        "verb": "source_wrong",
        "value": "1000",
        "target": {
            "kind": "statement",
            "source_id": "sources/standup.vtt",
            "message_id": "sources/standup.vtt#1",
            "quote": "q",
            "stated_value": "10000",
            "entity_name": "Alder",
            "attribute": "value",
            "entity_type": None,
        },
    }
    ledger_dir = ws / ".factpull" / "ledger"
    ledger_dir.mkdir(parents=True)
    (ledger_dir / "corrections.jsonl").write_text(
        json.dumps(record, ensure_ascii=False, sort_keys=True) + "\n", encoding="utf-8"
    )

    pipeline = dep_module("conversation-pipeline")
    correction_ledger = dep_module("correction-ledger")
    src = types.SimpleNamespace(
        source_id="sources/standup.vtt",
        kind="text",
        path=str(vtt),
        content_hash=hashlib.sha256(vtt.read_bytes()).hexdigest(),
        media_type="text/vtt",
        meta={},
    )
    scratch_ledger = tmp_path / "scratch_ledger"
    scratch_ledger.mkdir()
    conv = pipeline.build_conversations(
        [src], model=None, ledger_dir=str(scratch_ledger), repo_root=root
    )
    conv_model = field(conv, "model")
    entity_types = list(field(conv_model, "entity_types"))
    names = [field(e, "name") for e in entity_types]
    corr_name = "correction"
    n = 2
    while corr_name in names:
        corr_name = "correction_" + str(n)
        n += 1
    corr_type = correction_ledger.entity_type(name=corr_name, repo_root=root)

    con = duckdb.connect(str(tmp_path / "template.duckdb"))
    try:
        for et in entity_types:
            create_table(con, et)
        create_table(con, corr_type)
    finally:
        con.close()

    status = correction_ledger.status_row(record, "applied", "quote_changed")
    Applied = correction_ledger.Applied

    def stub_apply(ledger, current, records, *, repo_root="."):
        return Applied(
            runs=field(ledger, "runs"),
            observations=field(ledger, "observations"),
            statuses=[dict(status)],
            notes={},
            disputes=[],
        )

    monkeypatch.setattr(correction_ledger, "apply", stub_apply)

    capsys.readouterr()
    code = build_task.main(["build", "--workspace", str(ws)], repo_root=root)
    captured = capsys.readouterr()

    assert code == 0, captured.out + "\n" + captured.err
    lines = captured.out.splitlines()
    head = "Corrections: 1 applied, 0 not applied, 0 disputed"
    assert head in lines, captured.out
    idx = lines.index(head)
    assert idx + 1 < len(lines), captured.out
    assert lines[idx + 1] == "  x1 sources/standup.vtt: quote_changed", captured.out