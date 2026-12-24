# hotdocs-criterion: sha256:cd1ae6b2efbc72ab409fa9811828a5650608e53062db41944e154298ae84f85d
import hashlib
import importlib.util
import os
import stat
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


def _gen_dir():
    return next(p for p in Path(build_task.__file__).resolve().parents if p.name == "gen")


def _load_dependency(slug):
    gen = _gen_dir()
    module_name = slug.replace("-", "_")
    base = gen / slug
    path = base / (module_name + ".py")
    if not path.is_file():
        path = base / module_name / "__init__.py"
    return load_module(str(path), module_name)


def _ddl_type(logical):
    t = str(logical).strip()
    base = t.split("(")[0].strip().lower()
    if base == "string":
        return "VARCHAR"
    if base == "bigint":
        return "BIGINT"
    if base == "decimal":
        return "DECIMAL" + t[len("decimal"):]
    if base == "timestamp_tz":
        return "TIMESTAMPTZ"
    if base == "timestamp":
        return "TIMESTAMP"
    if base == "integer":
        return "INTEGER"
    if base == "smallint":
        return "SMALLINT"
    if base == "boolean":
        return "BOOLEAN"
    if base == "date":
        return "DATE"
    if base == "float32":
        return "FLOAT"
    if base == "float64":
        return "DOUBLE"
    return "VARCHAR"


def _quote(name):
    return '"' + str(name).replace('"', '""') + '"'


def _write_fake_dmt(tmp_path, log_path, template_path):
    script = tmp_path / "fake_dmt.py"
    lines = [
        "#!" + sys.executable,
        "import os",
        "import shutil",
        "import sys",
        "LOG = " + repr(str(log_path)),
        "TEMPLATE = " + repr(str(template_path)),
        "cmd = sys.argv[1] if len(sys.argv) > 1 else ''",
        "with open(LOG, 'a', encoding='utf-8') as f:",
        "    f.write(cmd + '\\n')",
        "if cmd == 'apply' and os.path.exists(TEMPLATE):",
        "    path = None",
        "    with open('profiles.yml', encoding='utf-8') as f:",
        "        for line in f:",
        "            s = line.strip()",
        "            if s.startswith('path:'):",
        "                path = s[5:].strip()",
        "                if len(path) >= 2 and path[0] == path[-1] and path[0] in ('\"', \"'\"):",
        "                    path = path[1:-1]",
        "                break",
        "    if path:",
        "        shutil.copyfile(TEMPLATE, path)",
        "if cmd == 'test':",
        "    print('Tests: 1 passed, 0 failed, 0 errored')",
        "sys.exit(0)",
        "",
    ]
    script.write_text("\n".join(lines), encoding="utf-8")
    os.chmod(str(script), os.stat(str(script)).st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return script


def test_ac_build_004(tmp_path, monkeypatch, capsys):
    gen = _gen_dir()
    tool_root = str(gen.parent)
    monkeypatch.chdir(tool_root)

    w = tmp_path / "ws"
    sources = w / "sources"
    sources.mkdir(parents=True)
    vtt_text = "WEBVTT\n\n00:00:01.000 --> 00:00:02.000\n<v Ada>We ship Friday.\n"
    vtt_path = sources / "standup.vtt"
    vtt_path.write_bytes(vtt_text.encode("utf-8"))

    duckdb_path = tmp_path / "factpull.duckdb"
    toml = (
        "[sources]\n"
        + "paths = [" + repr("sources") + "]\n"
        + "\n[model]\n"
        + "provider = " + repr("none") + "\n"
        + "\n[output]\n"
        + "duckdb_path = " + repr(str(duckdb_path)) + "\n"
    )
    (w / "factpull.toml").write_text(toml, encoding="utf-8")

    # Build the conversation model for the same source, model None, fresh ledger dir.
    cp = _load_dependency("conversation-pipeline")
    source = types.SimpleNamespace(
        source_id="sources/standup.vtt",
        kind="text",
        path=str(vtt_path),
        content_hash=hashlib.sha256(vtt_path.read_bytes()).hexdigest(),
        media_type="text/vtt",
        meta={},
    )
    assert cp.is_conversation_source(source)
    pre_ledger = tmp_path / "pre-ledger"
    pre_ledger.mkdir()
    pre_cache = tmp_path / "pre-llm"
    pre_cache.mkdir()
    conv = cp.build_conversations(
        [source],
        model=None,
        cache_dir=str(pre_cache),
        max_chars=6000,
        min_confidence=0.5,
        reserved=[],
        passes=2,
        ledger_dir=str(pre_ledger),
        now="2026-01-01T00:00:00Z",
        tables=[],
        repo_root=tool_root,
    )
    conv_model = field(conv, "model")

    template = tmp_path / "template.duckdb"
    con = duckdb.connect(str(template))
    try:
        for et in field(conv_model, "entity_types"):
            cols = []
            for f in field(et, "fields"):
                cols.append(_quote(field(f, "name")) + " " + _ddl_type(field(f, "type")))
            con.execute(
                "CREATE TABLE main." + _quote(field(et, "name")) + " (" + ", ".join(cols) + ")"
            )
    finally:
        con.close()

    log_path = tmp_path / "dmt.log"
    script = _write_fake_dmt(tmp_path, log_path, template)
    monkeypatch.setenv("FACTPULL_DMT", str(script))

    capsys.readouterr()
    rc = build_task.main(["build", "--workspace", str(w)], repo_root=tool_root)
    captured = capsys.readouterr()

    assert rc == 0, captured.err
    lines = captured.out.splitlines()
    assert len(lines) >= 4, captured.out
    assert lines[0] == "Read 0 table(s) from 0 source(s); skipped 0 source(s) of other kinds"
    assert lines[1] == (
        "Read 1 conversation(s) with 1 message(s) from 1 source(s); 0 fact(s) kept, 0 rejected"
    )
    assert lines[2] == "Discrepancies: 0 open, 0 accepted, 0 resolved"
    assert lines[3].startswith("Model: 18 entities, 17 relationships -> "), lines[3]

    con = duckdb.connect(str(duckdb_path), read_only=True)
    try:
        rows = con.execute('SELECT "text" FROM main."message"').fetchall()
    finally:
        con.close()
    assert len(rows) == 1
    assert rows[0][0] == "We ship Friday."

    log = [l for l in log_path.read_text(encoding="utf-8").splitlines() if l]
    positions = []
    start = 0
    for cmd in ["compile", "plan", "apply", "test"]:
        assert cmd in log[start:], log
        idx = log.index(cmd, start)
        positions.append(idx)
        start = idx + 1
    assert positions == sorted(positions)