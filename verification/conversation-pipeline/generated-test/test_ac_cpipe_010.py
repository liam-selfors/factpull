# hotdocs-criterion: sha256:ceba6844308f7b8471d0578f172bd6b96db7e5b1183eae1d5c8e4d89b79e9b0f
import hashlib
import importlib.util
import json
import sys
import types
from pathlib import Path

import conversation_pipeline


QUOTE = "Fred owns the launch plan"


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def _tool_module(slug):
    gen = next(p for p in Path(conversation_pipeline.__file__).resolve().parents if p.name == "gen")
    name = slug.replace("-", "_")
    base = gen / slug
    path = base / (name + ".py")
    if not path.is_file():
        path = base / name / "__init__.py"
    return load_module(str(path), name)


def _write_mbox(path):
    parts = []
    for n in range(1, 14):
        body = "Fred owns the launch plan." if n == 12 else "Note " + str(n) + "."
        minute = str(n).rjust(2, "0")
        parts.append(
            "From ada@x Mon Jan  1 09:" + minute + ":00 2024\n"
            + "From: ada@x\n"
            + "To: bo@x\n"
            + "Subject: Plan\n"
            + "Date: Mon, 01 Jan 2024 09:" + minute + ":00 +0000\n"
            + "Message-ID: <m" + str(n) + "@x>\n"
            + "Content-Type: text/plain; charset=utf-8\n"
            + "\n"
            + body + "\n"
            + "\n"
        )
    path.write_text("".join(parts), encoding="utf-8")


def test_ac_cpipe_010_reader_locations_kept_out_of_prompts(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    sources_dir = tmp_path / "sources"
    sources_dir.mkdir()
    mbox = sources_dir / "t.mbox"
    _write_mbox(mbox)
    ledger_dir = tmp_path / "l"
    ledger_dir.mkdir()

    content_hash = hashlib.sha256(mbox.read_bytes()).hexdigest()
    source = types.SimpleNamespace(
        source_id="sources/t.mbox",
        path=str(mbox),
        media_type="application/mbox",
        content_hash=content_hash,
        kind="text",
        meta={},
    )

    prompts = []

    def stub(system, user, schema, **kwargs):
        prompts.append((system, user))
        required = list((schema or {}).get("required", []))
        if QUOTE in str(user) and required == ["facts"]:
            return {"facts": [{"kind": "entity", "entity_type": "action_item",
                               "entity_name": "Launch plan", "quote": QUOTE,
                               "confidence": 0.9}]}
        return {name: [] for name in required}

    result = conversation_pipeline.build_conversations(
        [source], model="m", call=stub, ledger_dir=str(ledger_dir))

    assert prompts, "the stub model was never called"
    for system, user in prompts:
        assert "message 12" not in str(system)
        assert "message 12" not in str(user)

    batches = list(field(result, "batches"))
    found = False
    fact_message_ids = []
    for batch in batches:
        for row in field(batch, "provenance"):
            if field(row, "quote") == QUOTE and field(row, "location") == "message 12":
                found = True
        if field(batch, "entity") == "fact":
            columns = list(field(batch, "columns"))
            qi = columns.index("quote")
            mi = columns.index("message_id")
            for r in field(batch, "rows"):
                if r[qi] == QUOTE:
                    fact_message_ids.append(r[mi])
    assert found, "no ProvenanceRow with the quote at location 'message 12'"

    email_reader = _tool_module("email-reader")
    conversations = email_reader.read_email(str(mbox), "sources/t.mbox")
    expected = None
    for conv in conversations:
        for msg in field(conv, "messages"):
            if field(msg, "location") == "message 12":
                expected = field(msg, "message_id")
    assert expected is not None
    assert fact_message_ids, "no fact row holds the quote"
    assert all(mid == expected for mid in fact_message_ids)