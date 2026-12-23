# hotdocs-criterion: sha256:0e35e036556524d1da0807816bd84607353e0ec19b74108d6e25500f838884c4
import hashlib
import importlib.util
import json
import os
import sys
import types
from pathlib import Path

import duckdb

import build_task


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


VTT = "WEBVTT\n\n00:00:01.000 --> 00:00:02.000\n<v Ada>We ship Friday.\n"


def _gen_dir():
    return next(p for p in Path(build_task.__file__).resolve().parents if p.name == "gen")


def _load_dep(gen, slug):
    module_name = slug.replace("-", "_")
    base = gen / slug
    path = base / (module_name + ".py")
    if not path.is_file():
        path = base / module_name / "__init__.py"
    existing = sys.modules.get(module_name)
    if existing is not None and getattr(existing, "__file__", None):
        if Path(existing.__file__).resolve() == path.resolve():
            return existing
    return load_module(str(path), module_name)


def _duckdb_type(logical):
    t = logical.strip().lower()
    if t.startswith("string"):
        return "VARCHAR"
    if t == "bigint":
        return "BIGINT"
    if t == "integer":
        return "INTEGER"
    if t == "smallint":
        return "SMALLINT"
    if t.startswith("decimal"):
        return t.upper()
    if t == "timestamp_tz":
        return "TIMESTAMPTZ"
    if t == "timestamp":
        return "TIMESTAMP"
    if t == "date":
        return "DATE"
    if t == "boolean":
        return "BOOLEAN"
    if t == "float64":
        return "DOUBLE"
    if t == "float32":
        return "REAL"
    return "VARCHAR"


def _quote(name):
    return '"' + name.replace('"', '""') + '"'


def _write_fake_dmt(tmp_path, log_path, template_path):
    script = tmp_path / "fake_dmt"
    lines = [
        "#!" + sys.executable,
        "import os, shutil, sys",
        "cmd = sys.argv[1] if len(sys.argv) > 1 else ''",
        "with open(" + repr(str(log_path)) + ", 'a', encoding='utf-8') as f:",
        "    f.write(cmd + chr(10))",
        "if cmd == 'plan':",
        "    os.makedirs('target', exist_ok=True)",
        "    with open(os.path.join('target', 'plan.json'), 'w', encoding='utf-8') as f:",
        "        f.write('{' + chr(34) + 'steps' + chr(34) + ': []}')",
        "if cmd == 'apply':",
        "    tpl = " + repr(str(template_path)),
        "    if os.path.exists(tpl) and os.path.exists('profiles.yml'):",
        "        target = None",
        "        with open('profiles.yml', encoding='utf-8') as pf:",
        "            for line in pf:",
        "                s = line.strip()",
        "                if s.startswith('path:'):",
        "                    v = s[5:].strip()",
        "                    if len(v) >= 2 and v[0] == chr(39) and v[-1] == chr(39):",
        "                        v = v[1:-1].replace(chr(39) + chr(39), chr(39))",
        "                    elif len(v) >= 2 and v[0] == chr(34) and v[-1] == chr(34):",
        "                        v = v[1:-1]",
        "                    target = v",
        "        if target:",
        "            shutil.copyfile(tpl, target)",
        "if cmd == 'test':",
        "    print('Tests: 1 passed, 0 failed, 0 errored')",
        "sys.exit(0)",
    ]
    script.write_text("\n".join(lines) + "\n", encoding="utf-8")
    os.chmod(str(script), 0o755)
    return script


def test_ac_build_004_conversation_only_build(tmp_path, monkeypatch, capsys):
    gen = _gen_dir()
    repo_root = str(gen.parent)

    w = tmp_path / "ws"
    (w / "sources").mkdir(parents=True)
    vtt_path = w / "sources" / "standup.vtt"
    vtt_path.write_bytes(VTT.encode("utf-8"))

    duckdb_path = tmp_path / "factpull.duckdb"
    toml = (
        "[model]\n"
        "provider = \"none\"\n"
        "\n"
        "[output]\n"
        "duckdb_path = " + json.dumps(str(duckdb_path)) + "\n"
    )
    (w / "factpull.toml").write_text(toml, encoding="utf-8")

    # Conversation model for the same source, with model None and a fresh ledger dir.
    conv_pipeline = _load_dep(gen, "conversation-pipeline")
    source = types.SimpleNamespace(
        source_id="sources/standup.vtt",
        kind="text",
        path=str(vtt_path),
        content_hash=hashlib.sha256(VTT.encode("utf-8")).hexdigest(),
        media_type="text/vtt",
        meta={},
    )
    fresh_ledger = tmp_path / "fresh-ledger"
    fresh_ledger.mkdir()
    conv = conv_pipeline.build_conversations(
        [source],
        model=None,
        ledger_dir=str(fresh_ledger),
        now="2026-01-01T00:00:00Z",
        repo_root=repo_root,
    )
    model = field(conv, "model")

    template_path = tmp_path / "template.duckdb"
    con = duckdb.connect(str(template_path))
    try:
        for et in field(model, "entity_types"):
            cols = []
            for fl in field(et, "fields"):
                cols.append(_quote(field(fl, "name")) + " " + _duckdb_type(field(fl, "type")))
            con.execute(
                "CREATE TABLE main." + _quote(field(et, "name")) + " (" + ", ".join(cols) + ")"
            )
    finally:
        con.close()

    log_path = tmp_path / "dmt.log"
    script = _write_fake_dmt(tmp_path, log_path, template_path)
    monkeypatch.setenv("FACTPULL_DMT", str(script))

    capsys.readouterr()
    code = build_task.main(["build", "--workspace", str(w)], repo_root=repo_root)
    out = capsys.readouterr().out

    assert code == 0, out
    lines = out.splitlines()
    assert len(lines) >= 4, out
    assert lines[0] == "Read 0 table(s) from 0 source(s); skipped 0 source(s) of other kinds"
    assert lines[1] == (
        "Read 1 conversation(s) with 1 message(s) from 1 source(s); 0 fact(s) kept, 0 rejected"
    )
    assert lines[2] == "Discrepancies: 0 open, 0 accepted, 0 resolved"
    assert lines[3].startswith("Model: 17 entities, 15 relationships -> "), lines[3]

    con = duckdb.connect(str(duckdb_path), read_only=True)
    try:
        rows = con.execute('SELECT "text" FROM main."message"').fetchall()
    finally:
        con.close()
    assert rows == [("We ship Friday.",)]

    logged = [ln.strip() for ln in log_path.read_text(encoding="utf-8").splitlines() if ln.strip()]
    wanted = ["compile", "plan", "apply", "test"]
    positions = []
    start = 0
    for cmd in wanted:
        assert cmd in logged[start:], logged
        idx = logged.index(cmd, start)
        positions.append(idx)
        start = idx + 1
    assert positions == sorted(positions)