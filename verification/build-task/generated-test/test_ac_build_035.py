# hotdocs-criterion: sha256:d1030162eac578aec685b85463ab1714194e268a9a17c7a12966132b5dcf473a
import importlib.util
import json
import os
import re
import stat
import sys
from pathlib import Path

import build_task


def _gen_dir():
    here = Path(build_task.__file__).resolve()
    for p in here.parents:
        if p.name == "gen":
            return p
    return Path(os.getcwd()).resolve() / "gen"


GEN = _gen_dir()
ROOT = GEN.parent


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def dep_path(slug):
    name = slug.replace("-", "_")
    path = GEN / slug / (name + ".py")
    if not path.is_file():
        path = GEN / slug / name / "__init__.py"
    return path.resolve()


def dep(slug):
    name = slug.replace("-", "_")
    path = dep_path(slug)
    existing = sys.modules.get(name)
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and Path(existing_file).resolve() == path:
            return existing
    return load_module(str(path), name)


def modules_for(slug):
    path = dep_path(slug)
    found = []
    for mod in list(sys.modules.values()):
        f = getattr(mod, "__file__", None)
        if not f:
            continue
        try:
            if Path(f).resolve() == path:
                found.append(mod)
        except (OSError, ValueError, TypeError):
            continue
    return found


FAKE_DMT_BODY = (
    "arg = sys.argv[1] if len(sys.argv) > 1 else ''\n"
    "with open(LOG, 'a', encoding='utf-8') as f:\n"
    "    f.write(arg + '\\n')\n"
    "if arg == 'apply' and os.path.exists(TEMPLATE):\n"
    "    target = None\n"
    "    if os.path.exists('profiles.yml'):\n"
    "        with open('profiles.yml', encoding='utf-8') as f:\n"
    "            for line in f:\n"
    "                s = line.strip()\n"
    "                if s.startswith('path:'):\n"
    "                    v = s[len('path:'):].strip()\n"
    "                    if len(v) >= 2 and v[0] == v[-1] and v[0] in ('\\'', '\"'):\n"
    "                        v = v[1:-1]\n"
    "                    target = v\n"
    "    if target:\n"
    "        shutil.copyfile(TEMPLATE, target)\n"
    "if arg == 'test':\n"
    "    print('Tests: 1 passed, 0 failed, 0 errored')\n"
    "sys.exit(0)\n"
)


def make_fake_dmt(tmp_path, monkeypatch):
    log = tmp_path / "dmt.log"
    template = tmp_path / "template.duckdb"
    script = tmp_path / "fake_dmt"
    text = (
        "#!" + sys.executable + "\n"
        + "import os\n"
        + "import shutil\n"
        + "import sys\n"
        + "LOG = " + repr(str(log)) + "\n"
        + "TEMPLATE = " + repr(str(template)) + "\n"
        + FAKE_DMT_BODY
    )
    script.write_text(text, encoding="utf-8")
    script.chmod(script.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    monkeypatch.setenv("FACTPULL_DMT", str(script))
    return log, template


def make_workspace(ws, duckdb_path):
    ws.mkdir(parents=True)
    (ws / "sources").mkdir()
    toml = (
        "[sources]\n"
        + "paths = [\"sources\"]\n"
        + "\n"
        + "[model]\n"
        + "provider = \"none\"\n"
        + "\n"
        + "[output]\n"
        + "duckdb_path = " + json.dumps(str(duckdb_path)) + "\n"
    )
    (ws / "factpull.toml").write_text(toml, encoding="utf-8")
    ledger = ws / ".factpull" / "ledger"
    ledger.mkdir(parents=True)
    return ledger


def write_bytes(path, text):
    with open(path, "wb") as f:
        f.write(text.encode("utf-8"))


def duck_type(logical):
    t = str(logical).strip().lower()
    if t.startswith("string") or t == "json":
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
    if t == "boolean":
        return "BOOLEAN"
    if t == "date":
        return "DATE"
    if t == "float64":
        return "DOUBLE"
    if t == "float32":
        return "FLOAT"
    return "VARCHAR"


def create_table(con, entity_type):
    name = field(entity_type, "name")
    cols = []
    for fl in field(entity_type, "fields"):
        cols.append('"' + field(fl, "name") + '" ' + duck_type(field(fl, "type")))
    con.execute('CREATE TABLE main."' + name + '" (' + ", ".join(cols) + ")")


def test_unreadable_corrections_ledger_returns_3_before_dmt(tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(ROOT)
    log, _template = make_fake_dmt(tmp_path, monkeypatch)
    w = tmp_path / "w"
    ledger = make_workspace(w, tmp_path / "w.duckdb")
    write_bytes(w / "sources" / "forecast.csv", "contract_id,value\nALD-1,10000\n")
    write_bytes(ledger / "corrections.jsonl", "[1, 2]\n")

    capsys.readouterr()
    code = build_task.main(["build", "--workspace", str(w)], repo_root=str(ROOT))
    out, err = capsys.readouterr()

    assert code == 3, out + "\n" + err
    lines = err.splitlines()
    assert len(lines) == 1, err
    line = lines[0]
    assert line.startswith("factpull: ")
    assert "corrections.jsonl" in line
    assert re.search(r"(line\s*1\b|:1\b)", line), line
    assert (not log.exists()) or log.read_text(encoding="utf-8") == ""


def test_correction_reason_line_follows_corrections_line(tmp_path, monkeypatch, capsys):
    import duckdb

    monkeypatch.chdir(ROOT)
    log, template = make_fake_dmt(tmp_path, monkeypatch)
    w2 = tmp_path / "w2"
    ledger = make_workspace(w2, tmp_path / "w2.duckdb")
    write_bytes(
        w2 / "sources" / "standup.vtt",
        "WEBVTT\n\n00:00:01.000 --> 00:00:02.000\n<v Ada>We ship Friday.\n",
    )
    C = {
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
    write_bytes(
        ledger / "corrections.jsonl",
        json.dumps(C, ensure_ascii=False, sort_keys=True) + "\n",
    )

    source_discovery = dep("source-discovery")
    conversation_pipeline = dep("conversation-pipeline")
    sources = source_discovery.discover(
        [str(w2 / "sources")], [], str(w2), repo_root=str(ROOT)
    )
    conv_sources = [s for s in sources if conversation_pipeline.is_conversation_source(s)]
    assert len(conv_sources) == 1
    fresh_ledger = tmp_path / "fresh-ledger"
    fresh_ledger.mkdir()
    conv = conversation_pipeline.build_conversations(
        conv_sources,
        model=None,
        cache_dir=str(tmp_path / "llm"),
        reserved=[],
        ledger_dir=str(fresh_ledger),
        tables=[],
        repo_root=str(ROOT),
    )
    conv_model = field(conv, "model")

    correction_ledger = dep("correction-ledger")
    con = duckdb.connect(str(template))
    try:
        seen = set()
        for et in field(conv_model, "entity_types"):
            name = field(et, "name")
            if name in seen:
                continue
            seen.add(name)
            create_table(con, et)
        corr_et = correction_ledger.entity_type(repo_root=str(ROOT))
        if field(corr_et, "name") not in seen:
            create_table(con, corr_et)
    finally:
        con.close()

    status = correction_ledger.status_row(C, "applied", "quote_changed")

    def make_stub(module):
        def stub_apply(*args, **kwargs):
            ledger_value = args[0] if args else kwargs.get("ledger")
            return module.Applied(
                runs=list(field(ledger_value, "runs")),
                observations=list(field(ledger_value, "observations")),
                statuses=[dict(status)],
                notes={},
                disputes=[],
            )
        return stub_apply

    targets = modules_for("correction-ledger")
    if correction_ledger not in targets:
        targets.append(correction_ledger)
    for mod in targets:
        monkeypatch.setattr(mod, "apply", make_stub(mod))

    capsys.readouterr()
    code = build_task.main(["build", "--workspace", str(w2)], repo_root=str(ROOT))
    out, err = capsys.readouterr()

    assert code == 0, out + "\n" + err
    lines = out.splitlines()
    header = "Corrections: 1 applied, 0 not applied, 0 disputed"
    assert header in lines, out
    i = lines.index(header)
    assert i + 1 < len(lines), out
    assert lines[i + 1] == "  x1 sources/standup.vtt: quote_changed"