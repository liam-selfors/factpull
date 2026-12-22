# hotdocs-criterion: sha256:fc98a82a173b1ae4d32855ed29ca2234bfaea268a198ea5181753d6f1213f9ef
import json
import os
import socket
import sys

import pytest

import build_task


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


@pytest.fixture(autouse=True)
def _restore_record_loader():
    saved = sys.modules.get("record_loader")
    yield
    if saved is None:
        sys.modules.pop("record_loader", None)
    else:
        sys.modules["record_loader"] = saved


def _free_port():
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    return port


def _write_fake_record_loader(repo_root, calls_log, raise_flag):
    d = repo_root / "gen" / "record-loader"
    d.mkdir(parents=True, exist_ok=True)
    lines = [
        "import dataclasses",
        "import datetime",
        "import decimal",
        "import os",
        "from typing import Iterable",
        "",
        "CALLS_LOG = " + repr(str(calls_log)),
        "RAISE_FLAG = " + repr(str(raise_flag)),
        "PROVENANCE_TABLE = 'factpull_provenance'",
        "",
        "",
        "class LoadError(Exception):",
        "    pass",
        "",
        "",
        "@dataclasses.dataclass(eq=True, slots=True)",
        "class ProvenanceRow:",
        "    entity: str",
        "    entity_key: str",
        "    field: str",
        "    source_id: str",
        "    location: str",
        "    quote: str",
        "    confidence: float",
        "",
        "",
        "@dataclasses.dataclass(eq=True)",
        "class RowBatch:",
        "    entity: str",
        "    columns: list",
        "    types: list",
        "    rows: list",
        "    provenance: Iterable[ProvenanceRow]",
        "",
        "",
        "def _log(line):",
        "    with open(CALLS_LOG, 'a', encoding='utf-8') as f:",
        "        f.write(line + '\\n')",
        "",
        "",
        "def convert(text, logical_type):",
        "    if text is None:",
        "        return None",
        "    name = logical_type.split('(')[0]",
        "    try:",
        "        if name == 'boolean':",
        "            low = text.lower()",
        "            if low in ('true', 'yes'):",
        "                return True",
        "            if low in ('false', 'no'):",
        "                return False",
        "            raise ValueError(text)",
        "        if name in ('smallint', 'integer', 'bigint'):",
        "            return int(text)",
        "        if name == 'decimal':",
        "            return decimal.Decimal(text)",
        "        if name in ('float32', 'float64'):",
        "            return float(text)",
        "        if name == 'date':",
        "            return datetime.date.fromisoformat(text)",
        "        if name in ('timestamp', 'timestamp_tz'):",
        "            t = text",
        "            if t.endswith('Z'):",
        "                t = t[:-1] + '+00:00'",
        "            if len(t) > 10 and t[10] == ' ':",
        "                t = t[:10] + 'T' + t[11:]",
        "            return datetime.datetime.fromisoformat(t)",
        "    except Exception:",
        "        raise LoadError('cannot convert ' + repr(text) + ' to ' + logical_type)",
        "    return text",
        "",
        "",
        "def load(target, duckdb_path, postgres_url, schema, batches, *, repo_root='.'):",
        "    _log('load')",
        "    counts = {}",
        "    prov = 0",
        "    for b in batches:",
        "        counts[b.entity] = len(b.rows)",
        "        for _ in b.provenance:",
        "            prov += 1",
        "    counts[PROVENANCE_TABLE] = prov",
        "    return counts",
        "",
        "",
        "def empty_tables(postgres_url, schema, changed, tables, *, repo_root='.'):",
        "    _log('empty_tables')",
        "    if os.path.exists(RAISE_FLAG):",
        "        raise LoadError('boom')",
        "    return sorted(set(changed))",
        "",
        "",
        "def carry_audit(previous_path, next_path, *, repo_root='.'):",
        "    return 0",
        "",
    ]
    (d / "record_loader.py").write_text("\n".join(lines), encoding="utf-8")


def _write_fake_dmt(path, dmt_log, refused, keep_flag, exit1_flag, template):
    lines = [
        "#!" + sys.executable,
        "import os",
        "import shutil",
        "import sys",
        "LOG = " + repr(str(dmt_log)),
        "REFUSED = " + repr(str(refused)),
        "KEEP = " + repr(str(keep_flag)),
        "EXIT1 = " + repr(str(exit1_flag)),
        "TEMPLATE = " + repr(str(template)),
        "cmd = sys.argv[1] if len(sys.argv) > 1 else ''",
        "with open(LOG, 'a', encoding='utf-8') as f:",
        "    f.write(cmd + '\\n')",
        "if cmd == 'plan':",
        "    os.makedirs('target', exist_ok=True)",
        "    if os.path.exists(REFUSED):",
        "        shutil.copyfile(REFUSED, os.path.join('target', 'plan.json'))",
        "        if not os.path.exists(KEEP):",
        "            os.remove(REFUSED)",
        "        sys.exit(1 if os.path.exists(EXIT1) else 2)",
        "    with open(os.path.join('target', 'plan.json'), 'w', encoding='utf-8') as f:",
        "        f.write('{\"steps\": []}')",
        "    sys.exit(0)",
        "if cmd == 'apply':",
        "    if os.path.exists(TEMPLATE) and os.path.exists('profiles.yml'):",
        "        with open('profiles.yml', encoding='utf-8') as f:",
        "            for line in f:",
        "                s = line.strip()",
        "                if s.startswith('path:'):",
        "                    p = s[5:].strip().strip('\\'\"')",
        "                    shutil.copyfile(TEMPLATE, p)",
        "                    break",
        "    sys.exit(0)",
        "if cmd == 'test':",
        "    print('Tests: 1 passed, 0 failed, 0errored'.replace('0errored', '0 errored'))",
        "    sys.exit(0)",
        "sys.exit(0)",
        "",
    ]
    path.write_text("\n".join(lines), encoding="utf-8")
    os.chmod(str(path), 0o755)


def _refusal(table, column, code="E501", relation_key=None):
    return {
        "code": code,
        "relation_key": relation_key if relation_key is not None else "public." + table,
        "column": column,
        "message": "refused " + table + "." + column,
    }


def _run(base, monkeypatch, capsys, refused_doc, target="postgres", keep=False,
         exit1=False, raise_empty=False):
    base.mkdir(parents=True, exist_ok=True)
    ws = base / "ws"
    (ws / "sources").mkdir(parents=True)
    (ws / "sources" / "t.csv").write_text("id,name,city\n1,a,Oslo\n", encoding="utf-8")
    url = "postgresql://factpull@127.0.0.1:" + str(_free_port()) + "/factpull"
    toml = (
        "[sources]\n"
        "paths = [\"sources\"]\n"
        "\n"
        "[model]\n"
        "provider = \"none\"\n"
        "\n"
        "[output]\n"
        "target = " + json.dumps(target) + "\n"
        "duckdb_path = " + json.dumps(str(base / "factpull.duckdb")) + "\n"
        "postgres_url = " + json.dumps(url) + "\n"
    )
    (ws / "factpull.toml").write_text(toml, encoding="utf-8")

    repo_root = base / "repo"
    repo_root.mkdir()
    calls_log = base / "calls.log"
    raise_flag = base / "raise_empty"
    _write_fake_record_loader(repo_root, calls_log, raise_flag)
    if raise_empty:
        raise_flag.write_text("1", encoding="utf-8")

    dmt_log = base / "dmt.log"
    refused = base / "refused.json"
    keep_flag = base / "dmt_keep"
    exit1_flag = base / "dmt_exit1"
    template = base / "template.duckdb"
    dmt = base / "fake_dmt"
    _write_fake_dmt(dmt, dmt_log, refused, keep_flag, exit1_flag, template)
    if keep:
        keep_flag.write_text("1", encoding="utf-8")
    if exit1:
        exit1_flag.write_text("1", encoding="utf-8")
    refused.write_text(json.dumps(refused_doc), encoding="utf-8")

    monkeypatch.setenv("FACTPULL_DMT", str(dmt))

    build_json = ws / ".factpull" / "build.json"
    build_json.parent.mkdir(parents=True, exist_ok=True)
    build_json.write_text(
        json.dumps({"config_sha256": "0" * 64, "factpull": "unknown", "ledger_sha256": "0" * 64},
                   indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )

    capsys.readouterr()
    rc = build_task.main(["build", "--workspace", str(ws), "--force"], repo_root=str(repo_root))
    captured = capsys.readouterr()

    dmt_lines = dmt_log.read_text(encoding="utf-8").splitlines() if dmt_log.exists() else []
    calls = calls_log.read_text(encoding="utf-8").splitlines() if calls_log.exists() else []
    return {
        "rc": rc,
        "out": captured.out,
        "err": captured.err,
        "dmt": dmt_lines,
        "calls": calls,
        "build_json": build_json,
    }


def test_other_failed_plans_empty_nothing(tmp_path, monkeypatch, capsys):
    docs = [
        {"refusals": [_refusal("notes", "x")]},
        {"refusals": [_refusal("t", "city", code="E999")]},
        {"refusals": [_refusal("t", "city", relation_key="other.t")]},
        {"refusals": []},
        {"steps": []},
    ]
    for i, doc in enumerate(docs):
        r = _run(tmp_path / ("case" + str(i)), monkeypatch, capsys, doc)
        assert r["rc"] == 1, (doc, r["err"])
        assert "empty_tables" not in r["calls"], doc
        assert "load" not in r["calls"], doc
        assert r["dmt"] == ["compile", "plan"], doc
        assert "Emptied" not in r["out"], doc
        assert "factpull: dmt plan failed (exit 2)" in r["err"], doc
        assert "the tables are empty" not in r["err"], doc


def test_plan_exit_1_empties_nothing(tmp_path, monkeypatch, capsys):
    r = _run(tmp_path, monkeypatch, capsys, {"refusals": [_refusal("t", "city")]}, exit1=True)
    assert r["rc"] == 1
    assert "empty_tables" not in r["calls"]


def test_refusing_every_plan_never_plans_a_third_time(tmp_path, monkeypatch, capsys):
    r = _run(tmp_path, monkeypatch, capsys, {"refusals": [_refusal("t", "city")]}, keep=True)
    assert r["rc"] == 1
    assert r["dmt"] == ["compile", "plan", "plan"]
    assert r["calls"].count("empty_tables") == 1
    err_lines = [line for line in r["err"].splitlines() if line.strip()]
    assert err_lines
    assert err_lines[-1] == "factpull: the tables are empty until the next successful build"
    assert not r["build_json"].exists()


def test_empty_tables_load_error(tmp_path, monkeypatch, capsys):
    r = _run(tmp_path, monkeypatch, capsys, {"refusals": [_refusal("t", "city")]}, raise_empty=True)
    assert r["rc"] == 1
    assert r["dmt"] == ["compile", "plan"]
    assert "factpull: load failed: boom" in r["err"]
    assert not r["build_json"].exists()


def test_duckdb_target_does_not_replan(tmp_path, monkeypatch, capsys):
    r = _run(tmp_path, monkeypatch, capsys, {"refusals": [_refusal("t", "city")]}, target="duckdb")
    assert r["rc"] == 1
    assert r["dmt"] == ["compile", "plan"]
    assert "empty_tables" not in r["calls"]