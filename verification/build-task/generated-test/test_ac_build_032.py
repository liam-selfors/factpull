# hotdocs-criterion: sha256:3b13681ce71a9e3ad14b68c2e686170b4b75715b28449d8d892f6e255cbec0cf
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


VTT = "WEBVTT\n\n00:00:01.000 --> 00:00:02.000\n<v Ada>We ship Friday.\n"

REPLY_WITH_USAGE = (
    '{"type": "result", "is_error": false, "structured_output": {"facts": [], "groups": [], "links": []}, '
    '"usage": {"input_tokens": 3, "cache_creation_input_tokens": 20, "cache_read_input_tokens": 100, "output_tokens": 7}}'
)
REPLY_WITHOUT_USAGE = (
    '{"type": "result", "is_error": false, "structured_output": {"facts": [], "groups": [], "links": []}}'
)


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
        if Path(existing.__file__).resolve() == path.resolve():
            return existing
    return load_module(str(path), module_name)


def make_executable(path, text):
    path.write_text(text, encoding="utf-8")
    mode = os.stat(path).st_mode
    os.chmod(path, mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)


def write_claude_script(path, log_path, reply):
    text = (
        "#!" + sys.executable + "\n"
        "import sys\n"
        "with open(" + repr(str(log_path)) + ", 'a', encoding='utf-8') as f:\n"
        "    f.write('call\\n')\n"
        "sys.stdout.write(" + repr(reply) + " + '\\n')\n"
        "sys.stdout.flush()\n"
        "sys.exit(0)\n"
    )
    make_executable(path, text)


def write_dmt_script(path, log_path, template_path):
    text = (
        "#!" + sys.executable + "\n"
        "import os\n"
        "import shutil\n"
        "import sys\n"
        "arg = sys.argv[1] if len(sys.argv) > 1 else ''\n"
        "with open(" + repr(str(log_path)) + ", 'a', encoding='utf-8') as f:\n"
        "    f.write(arg + '\\n')\n"
        "if arg == 'apply':\n"
        "    tpl = " + repr(str(template_path)) + "\n"
        "    if os.path.exists(tpl) and os.path.exists('profiles.yml'):\n"
        "        target = None\n"
        "        with open('profiles.yml', encoding='utf-8') as f:\n"
        "            for line in f:\n"
        "                s = line.strip()\n"
        "                if s.startswith('path:'):\n"
        "                    target = s[len('path:'):].strip()\n"
        "                    if len(target) >= 2 and target[0] == target[-1] and target[0] in ('\"', \"'\"):\n"
        "                        target = target[1:-1]\n"
        "        if target:\n"
        "            shutil.copyfile(tpl, target)\n"
        "if arg == 'test':\n"
        "    print('Tests: 1 passed, 0 failed, 0 errored')\n"
        "sys.exit(0)\n"
    )
    make_executable(path, text)


def duck_type(logical):
    t = str(logical).strip()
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


def quote_ident(name):
    return '"' + str(name).replace('"', '""') + '"'


def make_template(tmp_path):
    cp = load_dependency("conversation-pipeline")
    src_dir = tmp_path / "template-src"
    src_dir.mkdir()
    vtt_path = src_dir / "standup.vtt"
    vtt_path.write_text(VTT, encoding="utf-8")
    source = types.SimpleNamespace(
        source_id="sources/standup.vtt",
        kind="text",
        path=str(vtt_path),
        content_hash=hashlib.sha256(vtt_path.read_bytes()).hexdigest(),
        media_type="text/vtt",
        meta={},
    )
    ledger_dir = tmp_path / "template-ledger"
    ledger_dir.mkdir()

    def call(*args, **kwargs):
        return {"facts": [], "groups": [], "links": []}

    conv = cp.build_conversations(
        [source],
        model="m",
        passes=2,
        ledger_dir=str(ledger_dir),
        now="2026-01-01T00:00:00Z",
        call=call,
    )
    model = field(conv, "model")
    template = tmp_path / "template.duckdb"
    con = duckdb.connect(str(template))
    try:
        for et in field(model, "entity_types"):
            cols = []
            for f in field(et, "fields"):
                cols.append(quote_ident(field(f, "name")) + " " + duck_type(field(f, "type")))
            con.execute(
                "CREATE TABLE main." + quote_ident(field(et, "name")) + " (" + ", ".join(cols) + ")"
            )
    finally:
        con.close()
    return template


def make_workspace(root):
    root.mkdir(parents=True)
    (root / "sources").mkdir()
    (root / "sources" / "standup.vtt").write_text(VTT, encoding="utf-8")
    duckdb_path = str(root / "factpull.duckdb")
    toml = (
        "[sources]\n"
        "paths = [\"sources\"]\n"
        "\n"
        "[model]\n"
        "provider = \"anthropic\"\n"
        "\n"
        "[output]\n"
        "duckdb_path = " + repr(duckdb_path) + "\n"
    )
    (root / "factpull.toml").write_text(toml, encoding="utf-8")
    return str(root)


def count_lines(path):
    if not path.exists():
        return 0
    return len([l for l in path.read_text(encoding="utf-8").splitlines() if l != ""])


def line_before_complete(out):
    lines = out.splitlines()
    assert "Build complete" in lines, out
    i = lines.index("Build complete")
    assert i >= 1, out
    return lines[i - 1]


def test_ac_build_032(tmp_path, monkeypatch, capsys):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)

    template = make_template(tmp_path)

    dmt = tmp_path / "fake_dmt"
    write_dmt_script(dmt, tmp_path / "dmt.log", template)
    monkeypatch.setenv("FACTPULL_DMT", str(dmt))

    # First workspace: replies report usage.
    calls_log = tmp_path / "calls.log"
    claude = tmp_path / "fake_claude"
    write_claude_script(claude, calls_log, REPLY_WITH_USAGE)
    monkeypatch.setenv("FACTPULL_CLAUDE", str(claude))

    w = make_workspace(tmp_path / "ws")

    capsys.readouterr()
    rc = build_task.main(["build", "--workspace", w])
    captured = capsys.readouterr()
    assert rc == 0, captured.out + captured.err

    n = count_lines(calls_log)
    assert n >= 1
    expected = (
        "Model usage: " + str(n) + " call(s), 0 from the cache; input " + str(3 * n)
        + " uncached, " + str(20 * n) + " cache write, " + str(100 * n)
        + " cache read; output " + str(7 * n)
    )
    assert line_before_complete(captured.out) == expected

    # Forced rebuild: every reply comes from the cache.
    rc2 = build_task.main(["build", "--workspace", w, "--force"])
    captured2 = capsys.readouterr()
    assert rc2 == 0, captured2.out + captured2.err
    assert count_lines(calls_log) == n
    expected2 = (
        "Model usage: 0 call(s), " + str(n) + " from the cache; input 0 uncached, 0 cache write, "
        "0 cache read; output 0 (partial: " + str(n)
        + " repl(ies) came from the cache, and what they cost when first made is not counted)"
    )
    assert line_before_complete(captured2.out) == expected2

    # Second workspace: replies report no usage.
    tmp2 = tmp_path / "second"
    tmp2.mkdir()
    calls_log2 = tmp2 / "calls.log"
    claude2 = tmp2 / "fake_claude"
    write_claude_script(claude2, calls_log2, REPLY_WITHOUT_USAGE)
    monkeypatch.setenv("FACTPULL_CLAUDE", str(claude2))

    w2 = make_workspace(tmp2 / "ws")
    before = count_lines(calls_log2)
    rc3 = build_task.main(["build", "--workspace", w2])
    captured3 = capsys.readouterr()
    assert rc3 == 0, captured3.out + captured3.err
    m = count_lines(calls_log2) - before
    assert m >= 1
    assert line_before_complete(captured3.out).endswith(
        " (partial: " + str(m) + " call(s) reported no usage)"
    )