# hotdocs-criterion: sha256:d6033ce9cb328817965f4011fe6815838af3bf350e18396ab4923961de5ec21b
import hashlib
import importlib.util
import json
import os
import sys
import types
from pathlib import Path

import duckdb

import build_task


VTT_TEXT = "WEBVTT\n\n00:00:01.000 --> 00:00:02.000\n<v Ada>We ship Friday.\n"


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def tool_root():
    gen = next(p for p in Path(build_task.__file__).resolve().parents if p.name == "gen")
    return gen.parent


def load_dependency(slug):
    root = tool_root()
    module_name = slug.replace("-", "_")
    base = root / "gen" / slug
    path = base / (module_name + ".py")
    if not path.is_file():
        path = base / module_name / "__init__.py"
    existing = sys.modules.get(module_name)
    if existing is not None and getattr(existing, "__file__", None):
        if Path(existing.__file__).resolve() == path.resolve():
            return existing
    return load_module(str(path), module_name)


def duck_type(logical):
    t = str(logical).strip()
    base = t.split("(")[0].strip().lower()
    if base == "string":
        return "VARCHAR"
    if base == "bigint":
        return "BIGINT"
    if base == "integer":
        return "INTEGER"
    if base == "smallint":
        return "SMALLINT"
    if base == "decimal":
        return "DECIMAL" + t[len("decimal"):]
    if base == "timestamp_tz":
        return "TIMESTAMPTZ"
    if base == "timestamp":
        return "TIMESTAMP"
    if base == "boolean":
        return "BOOLEAN"
    if base == "date":
        return "DATE"
    if base == "float64":
        return "DOUBLE"
    if base == "float32":
        return "REAL"
    return "VARCHAR"


def quote_ident(name):
    return '"' + str(name).replace('"', '""') + '"'


def write_fake_dmt(tmp_path, log_path, template_path):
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
        "    target = None",
        "    with open('profiles.yml', encoding='utf-8') as f:",
        "        for line in f:",
        "            s = line.strip()",
        "            if s.startswith('path:'):",
        "                v = s[5:].strip()",
        "                if len(v) >= 2 and v[0] == v[-1] and v[0] in " + repr("'\"") + ":",
        "                    q = v[0]",
        "                    v = v[1:-1]",
        "                    if q == " + repr("'") + ":",
        "                        v = v.replace(" + repr("''") + ", " + repr("'") + ")",
        "                target = v",
        "    if target:",
        "        shutil.copyfile(TEMPLATE, target)",
        "if cmd == 'test':",
        "    print('Tests: 1 passed, 0 failed, 0 errored')",
        "sys.exit(0)",
        "",
    ]
    script.write_text("\n".join(lines), encoding="utf-8")
    os.chmod(str(script), 0o755)
    return script


def test_ac_build_004_transcript_only_build(tmp_path, monkeypatch, capsys):
    root = tool_root()

    workspace = tmp_path / "ws"
    sources_dir = workspace / "sources"
    sources_dir.mkdir(parents=True)
    vtt_path = sources_dir / "standup.vtt"
    vtt_bytes = VTT_TEXT.encode("utf-8")
    vtt_path.write_bytes(vtt_bytes)

    duckdb_path = tmp_path / "factpull.duckdb"
    toml_text = (
        "[sources]\n"
        + "paths = [\"sources\"]\n"
        + "\n"
        + "[model]\n"
        + "provider = \"none\"\n"
        + "\n"
        + "[output]\n"
        + "duckdb_path = " + json.dumps(str(duckdb_path)) + "\n"
    )
    (workspace / "factpull.toml").write_text(toml_text, encoding="utf-8")

    # The conversation model for the same source, with model None and a fresh ledger dir.
    pipeline = load_dependency("conversation-pipeline")
    source = types.SimpleNamespace(
        source_id="sources/standup.vtt",
        kind="text",
        path=str(vtt_path),
        content_hash=hashlib.sha256(vtt_bytes).hexdigest(),
        media_type="text/vtt",
        meta={},
    )
    fresh_ledger = tmp_path / "fresh-ledger"
    fresh_ledger.mkdir()
    fresh_cache = tmp_path / "fresh-cache"
    conv = pipeline.build_conversations(
        [source],
        model=None,
        cache_dir=str(fresh_cache),
        ledger_dir=str(fresh_ledger),
        now="2026-01-01T00:00:00Z",
        repo_root=str(root),
    )
    conv_model = field(conv, "model")
    entity_types = list(field(conv_model, "entity_types"))
    relationships = list(field(conv_model, "relationships"))
    n_entities = len(entity_types)
    n_relationships = len(relationships)
    assert "message" in [field(e, "name") for e in entity_types]

    # Template database with every table the conversation model names.
    template_path = tmp_path / "template.duckdb"
    con = duckdb.connect(str(template_path))
    try:
        for et in entity_types:
            cols = []
            for f in field(et, "fields"):
                cols.append(quote_ident(field(f, "name")) + " " + duck_type(field(f, "type")))
            con.execute(
                "CREATE TABLE main." + quote_ident(field(et, "name")) + " (" + ", ".join(cols) + ")"
            )
    finally:
        con.close()

    log_path = tmp_path / "dmt.log"
    script = write_fake_dmt(tmp_path, log_path, template_path)
    monkeypatch.setenv("FACTPULL_DMT", str(script))

    capsys.readouterr()
    code = build_task.main(["build", "--workspace", str(workspace)], repo_root=str(root))
    captured = capsys.readouterr()

    assert code == 0, captured.err
    out_lines = captured.out.splitlines()
    assert len(out_lines) >= 4, captured.out
    assert out_lines[0] == "Read 0 table(s) from 0 source(s); skipped 0 source(s) of other kinds"
    assert out_lines[1] == (
        "Read 1 conversation(s) with 1 message(s) from 1 source(s); 0 fact(s) kept, 0 rejected"
    )
    assert out_lines[2] == "Discrepancies: 0 open, 0 accepted, 0 resolved"
    expected_model = (
        "Model: " + str(n_entities) + " entities, " + str(n_relationships) + " relationships -> "
    )
    assert out_lines[3].startswith(expected_model), out_lines[3]

    con = duckdb.connect(str(duckdb_path), read_only=True)
    try:
        rows = con.execute('SELECT "text" FROM main.message').fetchall()
    finally:
        con.close()
    assert rows == [("We ship Friday.",)]

    logged = log_path.read_text(encoding="utf-8").splitlines()
    wanted = [c for c in logged if c in ("compile", "plan", "apply", "test")]
    assert wanted == ["compile", "plan", "apply", "test"], logged