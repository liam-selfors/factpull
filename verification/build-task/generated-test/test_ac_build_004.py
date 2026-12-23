# hotdocs-criterion: sha256:c9d2e88394cc7992eff065fc79116d6d136ae356d6d6f85bdd7ae7792348cc1e
import hashlib
import importlib.util
import os
import shutil
import stat
import sys
import tempfile
import types
from pathlib import Path

import duckdb

import build_task


VTT_TEXT = "WEBVTT\n\n00:00:01.000 --> 00:00:02.000\n<v Ada>We ship Friday.\n"


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def _dependency_path(slug):
    module_name = slug.replace("-", "_")
    bases = [Path(os.getcwd()) / "gen" / slug]
    gen = next(p for p in Path(build_task.__file__).resolve().parents if p.name == "gen")
    bases.append(gen / slug)
    for base in bases:
        if base.is_dir():
            flat = base / (module_name + ".py")
            if flat.is_file():
                return flat, module_name
            pkg = base / module_name / "__init__.py"
            if pkg.is_file():
                return pkg, module_name
    raise AssertionError("dependency not found: " + slug)


def _load_dependency(slug):
    path, module_name = _dependency_path(slug)
    existing = sys.modules.get(module_name)
    if existing is not None and getattr(existing, "__file__", None):
        try:
            if Path(existing.__file__).resolve() == path.resolve():
                return existing
        except OSError:
            pass
    return load_module(str(path), module_name)


def _duckdb_type(logical):
    text = str(logical).strip()
    name = text.split("(", 1)[0].strip().lower()
    if name == "string":
        return "VARCHAR"
    if name == "bigint":
        return "BIGINT"
    if name == "integer":
        return "INTEGER"
    if name == "smallint":
        return "SMALLINT"
    if name == "decimal":
        return text.upper()
    if name == "timestamp_tz":
        return "TIMESTAMPTZ"
    if name == "timestamp":
        return "TIMESTAMP"
    if name == "boolean":
        return "BOOLEAN"
    if name == "date":
        return "DATE"
    if name == "float64":
        return "DOUBLE"
    if name == "float32":
        return "REAL"
    return "VARCHAR"


def _quote(ident):
    return '"' + str(ident).replace('"', '""') + '"'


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
        "with open(LOG, 'a') as f:",
        "    f.write(cmd + '\\n')",
        "if cmd == 'apply' and os.path.exists(TEMPLATE):",
        "    target = None",
        "    with open('profiles.yml', encoding='utf-8') as f:",
        "        for line in f:",
        "            s = line.strip()",
        "            if s.startswith('path:'):",
        "                target = s[len('path:'):].strip()",
        "                if len(target) >= 2 and target[0] == target[-1] and target[0] in ('\"', \"'\"):",
        "                    target = target[1:-1]",
        "    if target:",
        "        shutil.copyfile(TEMPLATE, target)",
        "if cmd == 'test':",
        "    print('Tests: 1 passed, 0 failed, 0 errored')",
        "sys.exit(0)",
    ]
    script.write_text("\n".join(lines) + "\n", encoding="utf-8")
    script.chmod(script.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return script


def test_ac_build_004_conversation_only_build(tmp_path, monkeypatch, capsys):
    w = tmp_path / "ws"
    sources = w / "sources"
    sources.mkdir(parents=True)
    vtt = sources / "standup.vtt"
    vtt.write_bytes(VTT_TEXT.encode("utf-8"))

    duckdb_path = tmp_path / "out.duckdb"
    toml = (
        "[model]\n"
        "provider = " + repr("none").replace("'", '"') + "\n"
        "\n"
        "[output]\n"
        "duckdb_path = " + repr(str(duckdb_path)) + "\n"
    )
    (w / "factpull.toml").write_text(toml, encoding="utf-8")

    # Build the conversation model the same way the build will, to create its tables.
    pipeline = _load_dependency("conversation-pipeline")
    source = types.SimpleNamespace(
        source_id="sources/standup.vtt",
        kind="text",
        path=str(vtt.resolve()),
        content_hash=hashlib.sha256(vtt.read_bytes()).hexdigest(),
        media_type="text/vtt",
        meta={},
    )
    ledger_dir = tempfile.mkdtemp(dir=str(tmp_path))
    conv = pipeline.build_conversations(
        [source],
        model=None,
        ledger_dir=ledger_dir,
        now="2026-01-01T00:00:00Z",
    )
    model = field(conv, "model")
    entity_types = field(model, "entity_types")
    assert entity_types

    template = tmp_path / "template.duckdb"
    con = duckdb.connect(str(template))
    try:
        for et in entity_types:
            cols = []
            for f in field(et, "fields"):
                cols.append(_quote(field(f, "name")) + " " + _duckdb_type(field(f, "type")))
            con.execute(
                "CREATE TABLE main." + _quote(field(et, "name")) + " (" + ", ".join(cols) + ")"
            )
    finally:
        con.close()

    log_path = tmp_path / "dmt.log"
    script = _write_fake_dmt(tmp_path, log_path, template)
    monkeypatch.setenv(build_task.DMT_ENV, str(script))

    rc = build_task.main(["build", "--workspace", str(w)])
    out = capsys.readouterr().out

    assert rc == 0, out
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

    logged = [line for line in log_path.read_text(encoding="utf-8").splitlines() if line]
    wanted = ["compile", "plan", "apply", "test"]
    pos = -1
    for cmd in wanted:
        assert cmd in logged[pos + 1:], logged
        pos = logged.index(cmd, pos + 1)