# hotdocs-criterion: sha256:76f4eecdeaaa0227174b734eba12815b9f83ca90d25f8d39c8cdaf82823fb94c
import hashlib
import importlib.util
import json
import os
import stat
import sys
import types
from pathlib import Path

import duckdb

import build_task


VTT_TEXT = "WEBVTT\n\n00:00:01.000 --> 00:00:02.000\n<v Ada>We ship Friday.\n"
EMPTY_REPLY = {"facts": [], "groups": [], "links": []}


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def gen_dir():
    return next(p for p in Path(build_task.__file__).resolve().parents if p.name == "gen")


def load_dependency(slug):
    module_name = slug.replace("-", "_")
    base = gen_dir() / slug
    path = base / (module_name + ".py")
    if not path.is_file():
        path = base / module_name / "__init__.py"
    existing = sys.modules.get(module_name)
    if existing is not None and getattr(existing, "__file__", None):
        try:
            if Path(existing.__file__).resolve() == path.resolve():
                return existing
        except OSError:
            pass
    return load_module(str(path), module_name)


def duck_type(logical):
    t = str(logical).strip().lower()
    if t.startswith("string"):
        return "VARCHAR"
    if t == "bigint":
        return "BIGINT"
    if t.startswith("decimal"):
        return "DECIMAL" + t[len("decimal"):].upper()
    if t == "timestamp_tz":
        return "TIMESTAMPTZ"
    if t == "timestamp":
        return "TIMESTAMP"
    if t == "integer":
        return "INTEGER"
    if t == "smallint":
        return "SMALLINT"
    if t == "boolean":
        return "BOOLEAN"
    if t == "date":
        return "DATE"
    if t == "float32":
        return "FLOAT"
    if t == "float64":
        return "DOUBLE"
    return "VARCHAR"


def quote_ident(name):
    return '"' + str(name).replace('"', '""') + '"'


def write_executable(path, text):
    path.write_text(text, encoding="utf-8")
    path.chmod(path.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)


def write_claude_script(path, calls_log, reply_text):
    text = (
        "#!" + sys.executable + "\n"
        "import sys\n"
        "with open(" + repr(str(calls_log)) + ", 'a', encoding='utf-8') as f:\n"
        "    f.write('call\\n')\n"
        "sys.stdout.write(" + repr(reply_text) + " + '\\n')\n"
        "sys.stdout.flush()\n"
        "sys.exit(0)\n"
    )
    write_executable(path, text)


def write_fake_dmt(path, dmt_log, template):
    text = (
        "#!" + sys.executable + "\n"
        "import os\n"
        "import shutil\n"
        "import sys\n"
        "arg = sys.argv[1] if len(sys.argv) > 1 else ''\n"
        "with open(" + repr(str(dmt_log)) + ", 'a', encoding='utf-8') as f:\n"
        "    f.write(arg + '\\n')\n"
        "if arg == 'apply':\n"
        "    template = " + repr(str(template)) + "\n"
        "    if os.path.exists(template) and os.path.exists('profiles.yml'):\n"
        "        target = None\n"
        "        with open('profiles.yml', encoding='utf-8') as f:\n"
        "            for line in f:\n"
        "                s = line.strip()\n"
        "                if s.startswith('path:'):\n"
        "                    target = s[5:].strip()\n"
        "                    if len(target) >= 2 and target[0] == target[-1] and target[0] in ('\\'', '\"'):\n"
        "                        target = target[1:-1]\n"
        "        if target:\n"
        "            shutil.copyfile(template, target)\n"
        "if arg == 'test':\n"
        "    print('Tests: 1 passed, 0 failed, 0 errored')\n"
        "sys.exit(0)\n"
    )
    write_executable(path, text)


def make_workspace(root, duckdb_path):
    root.mkdir(parents=True, exist_ok=True)
    (root / "sources").mkdir(exist_ok=True)
    (root / "sources" / "standup.vtt").write_text(VTT_TEXT, encoding="utf-8")
    toml = (
        "[sources]\n"
        "paths = [\"sources\"]\n"
        "\n"
        "[model]\n"
        "provider = \"anthropic\"\n"
        "\n"
        "[output]\n"
        "duckdb_path = " + repr(str(duckdb_path)) + "\n"
    )
    (root / "factpull.toml").write_text(toml, encoding="utf-8")
    return str(root)


def make_template(tmp_path, vtt_path):
    pipeline = load_dependency("conversation-pipeline")
    data = Path(vtt_path).read_bytes()
    source = types.SimpleNamespace(
        source_id="sources/standup.vtt",
        kind="text",
        path=str(vtt_path),
        content_hash=hashlib.sha256(data).hexdigest(),
        media_type="text/vtt",
        meta={},
    )
    ledger_dir = tmp_path / "template-ledger"
    ledger_dir.mkdir()
    cache_dir = tmp_path / "template-llm"
    cache_dir.mkdir()

    def call(*args, **kwargs):
        return {"facts": [], "groups": [], "links": []}

    result = pipeline.build_conversations(
        [source],
        model="m",
        cache_dir=str(cache_dir),
        passes=2,
        ledger_dir=str(ledger_dir),
        now="2026-01-01T00:00:00Z",
        call=call,
        repo_root=str(gen_dir().parent),
    )
    model = field(result, "model")
    template = tmp_path / "template.duckdb"
    con = duckdb.connect(str(template))
    try:
        for entity in field(model, "entity_types"):
            cols = []
            for f in field(entity, "fields"):
                cols.append(quote_ident(field(f, "name")) + " " + duck_type(field(f, "type")))
            con.execute(
                "CREATE TABLE IF NOT EXISTS main." + quote_ident(field(entity, "name"))
                + " (" + ", ".join(cols) + ")"
            )
    finally:
        con.close()
    return template


def count_lines(path):
    if not path.exists():
        return 0
    return len([l for l in path.read_text(encoding="utf-8").splitlines() if l.strip()])


def line_before_complete(out):
    lines = out.splitlines()
    assert "Build complete" in lines, out
    idx = lines.index("Build complete")
    assert idx > 0, out
    return lines[idx - 1]


def test_ac_build_032_model_usage_line(tmp_path, monkeypatch, capsys):
    calls_log = tmp_path / "calls.log"
    dmt_log = tmp_path / "dmt.log"

    w = make_workspace(tmp_path / "w", tmp_path / "out1.duckdb")
    template = make_template(tmp_path, Path(w) / "sources" / "standup.vtt")

    fake_dmt = tmp_path / "fake_dmt"
    write_fake_dmt(fake_dmt, dmt_log, template)
    monkeypatch.setenv("FACTPULL_DMT", str(fake_dmt))

    with_usage = {
        "type": "result",
        "is_error": False,
        "structured_output": {"facts": [], "groups": [], "links": []},
        "usage": {
            "input_tokens": 3,
            "cache_creation_input_tokens": 20,
            "cache_read_input_tokens": 100,
            "output_tokens": 7,
        },
    }
    claude1 = tmp_path / "fake_claude"
    write_claude_script(claude1, calls_log, json.dumps(with_usage))
    monkeypatch.setenv("FACTPULL_CLAUDE", str(claude1))

    capsys.readouterr()
    rc = build_task.main(["build", "--workspace", w])
    captured = capsys.readouterr()
    assert rc == 0, captured.out + "\n" + captured.err
    n = count_lines(calls_log)
    assert n >= 1
    expected = (
        "Model usage: " + str(n) + " call(s), 0 from the cache; input "
        + str(3 * n) + " uncached, " + str(20 * n) + " cache write, "
        + str(100 * n) + " cache read; output " + str(7 * n)
    )
    assert line_before_complete(captured.out) == expected

    rc = build_task.main(["build", "--workspace", w, "--force"])
    captured = capsys.readouterr()
    assert rc == 0, captured.out + "\n" + captured.err
    assert count_lines(calls_log) == n
    expected = (
        "Model usage: 0 call(s), " + str(n) + " from the cache; input 0 uncached, "
        "0 cache write, 0 cache read; output 0 (partial: " + str(n)
        + " repl(ies) came from the cache, and what they cost when first made is not counted)"
    )
    assert line_before_complete(captured.out) == expected

    w2 = make_workspace(tmp_path / "w2", tmp_path / "out2.duckdb")
    without_usage = {
        "type": "result",
        "is_error": False,
        "structured_output": {"facts": [], "groups": [], "links": []},
    }
    claude2 = tmp_path / "fake_claude_no_usage"
    write_claude_script(claude2, calls_log, json.dumps(without_usage))
    monkeypatch.setenv("FACTPULL_CLAUDE", str(claude2))

    before = count_lines(calls_log)
    rc = build_task.main(["build", "--workspace", w2])
    captured = capsys.readouterr()
    m = count_lines(calls_log) - before
    assert m >= 1, captured.out + "\n" + captured.err
    line = line_before_complete(captured.out)
    assert line.startswith("Model usage: "), line
    assert line.endswith(" (partial: " + str(m) + " call(s) reported no usage)"), line