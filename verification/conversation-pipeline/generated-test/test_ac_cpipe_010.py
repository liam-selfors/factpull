# hotdocs-criterion: sha256:93dc821c22fd6081c5ace0ee1d9276cdd08b654b85382d310b2ab32cf8b857cc
import datetime
import email.message
import email.utils
import hashlib
import importlib.util
import json
import mailbox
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
    box = mailbox.mbox(str(path))
    try:
        for n in range(1, 14):
            msg = email.message.EmailMessage()
            msg["From"] = "ada@x"
            msg["To"] = "team@x"
            msg["Subject"] = "Note " + str(n)
            msg["Date"] = email.utils.format_datetime(
                datetime.datetime(2025, 3, 1, 9, n, 0, tzinfo=datetime.timezone.utc)
            )
            msg["Message-ID"] = "<m" + str(n) + "@x>"
            body = "Fred owns the launch plan." if n == 12 else "Note " + str(n) + "."
            msg.set_content(body)
            box.add(msg)
        box.flush()
    finally:
        box.close()


def test_ac_cpipe_010(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    (tmp_path / "sources").mkdir()
    mbox_path = tmp_path / "sources" / "t.mbox"
    _write_mbox(mbox_path)
    ledger_dir = tmp_path / "l"
    ledger_dir.mkdir()
    log_path = tmp_path / "calls.log"

    def stub(system, user, schema, model=None, cache_dir=None, **kwargs):
        with open(log_path, "a", encoding="utf-8") as fh:
            fh.write(json.dumps({"system": system, "user": user}) + "\n")
        required = list((schema or {}).get("required", []))
        prompt = str(system) + "\n" + str(user)
        if QUOTE in prompt and "facts" in required:
            return {"facts": [{"kind": "entity", "entity_type": "action_item",
                               "entity_name": "Launch plan", "quote": QUOTE,
                               "confidence": 0.9}]}
        return {name: [] for name in required}

    source = types.SimpleNamespace(
        source_id="sources/t.mbox",
        path=str(mbox_path.resolve()),
        media_type="application/mbox",
        content_hash=hashlib.sha256(mbox_path.read_bytes()).hexdigest(),
    )

    result = conversation_pipeline.build_conversations(
        [source], model="m", call=stub, ledger_dir=str(ledger_dir)
    )

    # The stub ran, and no prompt contains "message 12".
    assert log_path.is_file()
    lines = [json.loads(line) for line in log_path.read_text(encoding="utf-8").splitlines() if line.strip()]
    assert lines
    assert any(QUOTE in entry["user"] for entry in lines)
    for entry in lines:
        assert "message 12" not in entry["system"]
        assert "message 12" not in entry["user"]

    # Message 12's id as email-reader gives it.
    email_reader = _tool_module("email-reader")
    convs = email_reader.read_email(str(mbox_path.resolve()), "sources/t.mbox")
    expected_ids = [
        field(m, "message_id")
        for c in convs
        for m in field(c, "messages")
        if field(m, "location") == "message 12"
    ]
    assert len(expected_ids) == 1
    expected_id = expected_ids[0]

    batches = list(field(result, "batches"))
    found_prov = False
    fact_message_ids = []
    for batch in batches:
        for row in field(batch, "provenance"):
            if field(row, "quote") == QUOTE and field(row, "location") == "message 12":
                found_prov = True
        if field(batch, "entity") == "fact":
            columns = list(field(batch, "columns"))
            if "quote" in columns and "message_id" in columns:
                qi = columns.index("quote")
                mi = columns.index("message_id")
                for r in field(batch, "rows"):
                    if r[qi] == QUOTE:
                        fact_message_ids.append(r[mi])

    assert found_prov, "no ProvenanceRow with the quote and location 'message 12'"
    assert fact_message_ids, "no fact row for the quote"
    assert all(mid == expected_id for mid in fact_message_ids)