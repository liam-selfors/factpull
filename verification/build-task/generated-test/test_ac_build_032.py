# hotdocs-criterion: sha256:c2fb88fc65a915741b0dc4993479179a4cc6e86cac23c203cbbe6a3bb78ebd20
import hashlib
import importlib.util
import json
import os
import stat
import sys
from pathlib import Path

import duckdb

import build_task


VTT_TEXT = "WEBVTT\n\n00:00:01.000 --> 00:00:02.000\n<v Ada>We ship Friday.\n"
EMPTY_REPLY = {"facts": [], "groups": [], "links": []}


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def gen_dir():
    return next(p for p in Path(build_task.__file__).resolve().parents if p.name == "gen")


def load_dependency(slug):
    module_name = slug.replace("-", "_")
    base = gen_dir() / slug
    flat = base / (module_name + ".py")
    path = flat if flat.is_file() else base / module_name / "__init__.py"
    return load_module(str(path), module_name)


def make_executable(path, text):
    path.write_text(text, encoding="utf-8")
    mode = os.stat(path).st_mode
    os.chmod(path, mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)


def write_claude_script(path, calls_log, reply_text):
    lines = [
        "#!" + sys.executable,
        "import select",
        "import sys",
        "try:",
        "    r, _, _ = select.select([sys.stdin], [], [], 1.0)",
        "    if r:",
        "        sys.stdin.read()",
        "except Exception:",
        "    pass",
        "with open(" + repr(str(calls_log)) + ", 'a', encoding='utf-8') as f:",
        "    f.write(" + repr("call\n") + ")",
        "sys.stdout.write(" + repr(reply_text + "\n") + ")",
        "sys.stdout.flush()",
        "sys.exit(0)",
    ]
    make_executable(path, "\n".join(lines) + "\n")


def write_fake_dmt(path, dmt_log, template):
    lines = [
        "#!" + sys.executable,
        "import os",
        "import shutil",
        "import sys",
        "arg = sys.argv[1] if len(sys.argv) > 1 else ''",
        "with open(" + repr(str(dmt_log)) + ", 'a', encoding='utf-8') as f:",
        "    f.write(arg + " + repr("\n") + ")",
        "if arg == 'apply':",
        "    template = " + repr(str(template)),
        "    if os.path.exists(template) and os.path.exists('profiles.yml'):",
        "        target = None",
        "        with open('profiles.yml', encoding='utf-8') as pf:",
        "            for line in pf:",
        "                s = line.strip()",
        "                if s.startswith('path:'):",
        "                    v = s[len('path:'):].strip()",
        "                    if len(v) >= 2 and v[0] == v[-1] and v[0] in ('\"', \"'\"):",
        "                        v = v[1:-1]",
        "                    target = v",
        "                    break",
        "        if target:",
        "            shutil.copyfile(template, target)",
        "if arg == 'test':",
        "    sys.stdout.write(" + repr("Tests: 1 passed, 0 failed, 0 errored\n") + ")",
        "sys.exit(0)",
    ]
    make_executable(path, "\n".join(lines) + "\n")


def make_workspace(root, duckdb_path):
    root.mkdir(parents=True, exist_ok=True)
    (root / "sources").mkdir(exist_ok=True)
    (root / "sources" / "standup.vtt").write_bytes(VTT_TEXT.encode("utf-8"))
    toml = (
        "[sources]\n"
        + "paths = [\"sources\"]\n"
        + "\n"
        + "[model]\n"
        + "provider = \"anthropic\"\n"
        + "\n"
        + "[extract]\n"
        + "passes = 2\n"
        + "\n"
        + "[output]\n"
        + "duckdb_path = " + json.dumps(str(duckdb_path)) + "\n"
    )
    (root / "factpull.toml").write_text(toml, encoding="utf-8")
    return str(root)


class _Src:
    def __init__(self, source_id, path, media_type, content_hash):
        self.source_id = source_id
        self.path = path
        self.media_type = media_type
        self.content_hash = content_hash
        self.kind = "text"
        self.meta = {}


def duck_type(logical):
    t = str(logical).strip()
    low = t.lower()
    if low.startswith("string"):
        return "VARCHAR"
    if low == "bigint":
        return "BIGINT"
    if low.startswith("decimal"):
        return "DECIMAL" + t[len("decimal"):]
    if low == "timestamp_tz":
        return "TIMESTAMPTZ"
    if low == "integer":
        return "INTEGER"
    if low == "smallint":
        return "SMALLINT"
    if low == "boolean":
        return "BOOLEAN"
    if low == "date":
        return "DATE"
    if low == "timestamp":
        return "TIMESTAMP"
    if low == "float64":
        return "DOUBLE"
    if low == "float32":
        return "REAL"
    return "VARCHAR"


def make_template(tmp_path):
    pipeline = load_dependency("conversation-pipeline")
    src_dir = tmp_path / "template_src"
    src_dir.mkdir()
    vtt = src_dir / "standup.vtt"
    data = VTT_TEXT.encode("utf-8")
    vtt.write_bytes(data)
    source = _Src("sources/standup.vtt", str(vtt), "text/vtt", hashlib.sha256(data).hexdigest())
    ledger_dir = tmp_path / "template_ledger"
    ledger_dir.mkdir()

    def call(*args, **kwargs):
        return {"facts": [], "groups": [], "links": []}

    built = pipeline.build_conversations(
        [source],
        model="m",
        passes=2,
        ledger_dir=str(ledger_dir),
        now="2026-01-01T00:00:00Z",
        call=call,
    )
    model = field(built, "model")
    template = tmp_path / "template.duckdb"
    con = duckdb.connect(str(template))
    try:
        for et in field(model, "entity_types"):
            name = field(et, "name")
            cols = []
            for f in field(et, "fields"):
                cols.append('"' + field(f, "name") + '" ' + duck_type(field(f, "type")))
            con.execute('CREATE TABLE "main"."' + name + '" (' + ", ".join(cols) + ")")
    finally:
        con.close()
    return template


def line_before_complete(out):
    lines = out.splitlines()
    assert "Build complete" in lines, out
    i = lines.index("Build complete")
    assert i >= 1, out
    return lines[i - 1]


def count_lines(path):
    if not path.exists():
        return 0
    return len([l for l in path.read_text(encoding="utf-8").splitlines() if l != ""])


def test_ac_build_032_model_usage_line(tmp_path, monkeypatch, capsys):
    template = make_template(tmp_path)

    dmt_log = tmp_path / "dmt.log"
    dmt = tmp_path / "fake_dmt"
    write_fake_dmt(dmt, dmt_log, template)
    monkeypatch.setenv("FACTPULL_DMT", str(dmt))

    calls_log = tmp_path / "calls.log"
    reply_with_usage = json.dumps({
        "type": "result",
        "is_error": False,
        "structured_output": EMPTY_REPLY,
        "usage": {"input_tokens": 3, "cache_creation_input_tokens": 20,
                  "cache_read_input_tokens": 100, "output_tokens": 7},
    })
    claude = tmp_path / "fake_claude"
    write_claude_script(claude, calls_log, reply_with_usage)
    monkeypatch.setenv("FACTPULL_CLAUDE", str(claude))

    w = make_workspace(tmp_path / "w", tmp_path / "w.duckdb")

    capsys.readouterr()
    rc = build_task.main(["build", "--workspace", w])
    out = capsys.readouterr().out
    assert rc == 0, out
    n = count_lines(calls_log)
    assert n >= 1
    expected = (
        "Model usage: " + str(n) + " call(s), 0 from the cache; input "
        + str(3 * n) + " uncached, " + str(20 * n) + " cache write, "
        + str(100 * n) + " cache read; output " + str(7 * n)
    )
    assert line_before_complete(out) == expected

    rc = build_task.main(["build", "--workspace", w, "--force"])
    out = capsys.readouterr().out
    assert rc == 0, out
    assert count_lines(calls_log) == n
    expected = (
        "Model usage: 0 call(s), " + str(n) + " from the cache; input 0 uncached, "
        + "0 cache write, 0 cache read; output 0 (partial: " + str(n)
        + " repl(ies) came from the cache, and what they cost when first made is not counted)"
    )
    assert line_before_complete(out) == expected

    reply_without_usage = json.dumps({
        "type": "result",
        "is_error": False,
        "structured_output": EMPTY_REPLY,
    })
    claude2 = tmp_path / "fake_claude_nousage"
    write_claude_script(claude2, calls_log, reply_without_usage)
    monkeypatch.setenv("FACTPULL_CLAUDE", str(claude2))

    w2 = make_workspace(tmp_path / "w2", tmp_path / "w2.duckdb")
    before = count_lines(calls_log)
    rc = build_task.main(["build", "--workspace", w2])
    out = capsys.readouterr().out
    assert rc == 0, out
    m = count_lines(calls_log) - before
    assert m >= 1
    assert line_before_complete(out).endswith(
        " (partial: " + str(m) + " call(s) reported no usage)"
    )