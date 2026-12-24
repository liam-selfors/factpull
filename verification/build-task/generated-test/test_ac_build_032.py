# hotdocs-criterion: sha256:61525c5011774d01b7f6249c1fa88b91360249815241278be584e029aad86cec
import hashlib
import importlib.util
import json
import os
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


def find_gen():
    try:
        here = Path(build_task.__file__).resolve()
    except Exception:
        here = None
    if here is not None:
        for p in here.parents:
            if p.name == "gen":
                return p
    cand = Path(os.getcwd()).resolve() / "gen"
    if cand.is_dir():
        return cand
    return None


def tool_root():
    gen = find_gen()
    if gen is None:
        return os.getcwd()
    return str(gen.parent)


VTT = "WEBVTT\n\n00:00:01.000 --> 00:00:02.000\n<v Ada>We ship Friday.\n"
EMPTY = {"facts": [], "groups": [], "links": []}
USAGE = {"input_tokens": 3, "cache_creation_input_tokens": 20,
         "cache_read_input_tokens": 100, "output_tokens": 7}


def load_dependency(slug):
    name = slug.replace("-", "_")
    gen = find_gen()
    if gen is None:
        gen = Path(os.getcwd()) / "gen"
    base = gen / slug
    path = base / (name + ".py")
    if not path.is_file():
        path = base / name / "__init__.py"
    return load_module(str(path), name)


def write_exe(path, text):
    path.write_text(text, encoding="utf-8")
    path.chmod(path.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)


def claude_script(path, log_path, reply):
    text = (
        "#!" + sys.executable + "\n"
        "import sys\n"
        "with open(" + repr(str(log_path)) + ", 'a', encoding='utf-8') as f:\n"
        "    f.write('call\\n')\n"
        "sys.stdout.write(" + repr(json.dumps(reply)) + " + '\\n')\n"
        "sys.stdout.flush()\n"
        "sys.exit(0)\n"
    )
    write_exe(path, text)


def dmt_script(path, log_path, template):
    text = (
        "#!" + sys.executable + "\n"
        "import os, re, shutil, sys\n"
        "cmd = sys.argv[1] if len(sys.argv) > 1 else ''\n"
        "with open(" + repr(str(log_path)) + ", 'a', encoding='utf-8') as f:\n"
        "    f.write(cmd + '\\n')\n"
        "if cmd == 'apply':\n"
        "    tpl = " + repr(str(template)) + "\n"
        "    if os.path.exists(tpl):\n"
        "        with open('profiles.yml', encoding='utf-8') as f:\n"
        "            prof = f.read()\n"
        "        m = re.search(r'^\\s*path:\\s*(.+?)\\s*$', prof, re.M)\n"
        "        p = m.group(1).strip()\n"
        "        if len(p) >= 2 and p[0] == p[-1] and p[0] in '\\'\"':\n"
        "            p = p[1:-1]\n"
        "        shutil.copyfile(tpl, p)\n"
        "if cmd == 'test':\n"
        "    print('Tests: 1 passed, 0 failed, 0 errored')\n"
        "sys.exit(0)\n"
    )
    write_exe(path, text)


def make_workspace(root):
    root.mkdir(parents=True)
    (root / "sources").mkdir()
    (root / "sources" / "standup.vtt").write_text(VTT, encoding="utf-8")
    toml = (
        "[sources]\n"
        "paths = [\"sources\"]\n\n"
        "[model]\n"
        "provider = \"anthropic\"\n\n"
        "[output]\n"
        "duckdb_path = " + json.dumps(str(root / "factpull.duckdb")) + "\n"
    )
    (root / "factpull.toml").write_text(toml, encoding="utf-8")
    return str(root)


def duck_type(t):
    t = t.strip()
    low = t.lower()
    if low == "string" or low.startswith("string("):
        return "VARCHAR"
    if low == "bigint":
        return "BIGINT"
    if low.startswith("decimal"):
        return "DECIMAL" + t[len("decimal"):]
    if low == "timestamp_tz":
        return "TIMESTAMPTZ"
    if low == "timestamp":
        return "TIMESTAMP"
    if low == "integer":
        return "INTEGER"
    if low == "smallint":
        return "SMALLINT"
    if low == "boolean":
        return "BOOLEAN"
    if low == "date":
        return "DATE"
    if low == "float64":
        return "DOUBLE"
    if low == "float32":
        return "REAL"
    return "VARCHAR"


def make_template(tmp_path):
    vtt = tmp_path / "probe" / "standup.vtt"
    vtt.parent.mkdir()
    vtt.write_text(VTT, encoding="utf-8")
    data = vtt.read_bytes()
    source = types.SimpleNamespace(
        source_id="sources/standup.vtt", kind="text", path=str(vtt),
        content_hash=hashlib.sha256(data).hexdigest(), media_type="text/vtt", meta={})
    ledger_dir = tmp_path / "probe-ledger"
    ledger_dir.mkdir()

    def call(*args, **kwargs):
        return {"facts": [], "groups": [], "links": []}

    pipeline = load_dependency("conversation-pipeline")
    conv = pipeline.build_conversations(
        [source], model="m", passes=2, ledger_dir=str(ledger_dir),
        now="2026-01-01T00:00:00Z", call=call, repo_root=tool_root())
    model = field(conv, "model")

    import duckdb

    template = tmp_path / "template.duckdb"
    con = duckdb.connect(str(template))
    try:
        for et in field(model, "entity_types"):
            cols = []
            for f in field(et, "fields"):
                cols.append('"' + field(f, "name") + '" ' + duck_type(field(f, "type")))
            con.execute('CREATE TABLE main."' + field(et, "name") + '" (' + ", ".join(cols) + ")")
    finally:
        con.close()
    return template


def count_lines(path):
    if not path.exists():
        return 0
    return len([ln for ln in path.read_text(encoding="utf-8").splitlines() if ln.strip()])


def line_before_complete(out):
    lines = out.splitlines()
    assert "Build complete" in lines, out
    i = lines.index("Build complete")
    assert i >= 1, out
    return lines[i - 1]


def test_ac_build_032(tmp_path, monkeypatch, capsys):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    root = tool_root()
    template = make_template(tmp_path)

    calls_log = tmp_path / "calls.log"
    dmt_log = tmp_path / "dmt.log"
    dmt = tmp_path / "fake_dmt"
    dmt_script(dmt, dmt_log, template)
    monkeypatch.setenv("FACTPULL_DMT", str(dmt))

    claude = tmp_path / "fake_claude"
    reply = {"type": "result", "is_error": False, "structured_output": EMPTY, "usage": USAGE}
    claude_script(claude, calls_log, reply)
    monkeypatch.setenv("FACTPULL_CLAUDE", str(claude))

    w = make_workspace(tmp_path / "ws")
    capsys.readouterr()

    rc = build_task.main(["build", "--workspace", w], repo_root=root)
    captured = capsys.readouterr()
    out = captured.out
    assert rc == 0, out + captured.err
    n = count_lines(calls_log)
    assert n >= 1
    expected = ("Model usage: " + str(n) + " call(s), 0 from the cache; input "
                + str(3 * n) + " uncached, " + str(20 * n) + " cache write, "
                + str(100 * n) + " cache read; output " + str(7 * n))
    assert line_before_complete(out) == expected

    rc = build_task.main(["build", "--workspace", w, "--force"], repo_root=root)
    captured = capsys.readouterr()
    out = captured.out
    assert rc == 0, out + captured.err
    assert count_lines(calls_log) == n
    expected = ("Model usage: 0 call(s), " + str(n) + " from the cache; input 0 uncached, "
                "0 cache write, 0 cache read; output 0 (partial: " + str(n)
                + " repl(ies) came from the cache, and what they cost when first made is not counted)")
    assert line_before_complete(out) == expected

    claude2 = tmp_path / "fake_claude_nousage"
    reply2 = {"type": "result", "is_error": False, "structured_output": EMPTY}
    claude_script(claude2, calls_log, reply2)
    monkeypatch.setenv("FACTPULL_CLAUDE", str(claude2))
    w2 = make_workspace(tmp_path / "ws2")

    before = count_lines(calls_log)
    rc = build_task.main(["build", "--workspace", w2], repo_root=root)
    captured = capsys.readouterr()
    out = captured.out
    m = count_lines(calls_log) - before
    assert m >= 1
    assert line_before_complete(out).endswith(" (partial: " + str(m) + " call(s) reported no usage)")