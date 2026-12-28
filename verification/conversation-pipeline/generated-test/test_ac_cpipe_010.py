# hotdocs-criterion: sha256:3ed20729edc583ee2937a31f6dfc58c1f23a9ca6df04683d7f42a477deaa9356
import copy
import hashlib
import importlib.util
import os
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
    flat = base / (name + ".py")
    path = flat if flat.is_file() else base / name / "__init__.py"
    existing = sys.modules.get(name)
    if existing is not None and getattr(existing, "__file__", None):
        if Path(existing.__file__).resolve() == path.resolve():
            return existing
    return load_module(str(path), name)


def _write_mbox(path):
    parts = []
    for n in range(1, 14):
        body = QUOTE + "." if n == 12 else "Note " + str(n) + "."
        minute = str(n).rjust(2, "0")
        parts.append(
            "From ada@x Mon Jan  1 09:" + minute + ":00 2024\n"
            + "From: ada@x\n"
            + "To: bo@x\n"
            + "Subject: Plan\n"
            + "Message-ID: <m" + str(n) + "@x>\n"
            + "Date: Mon, 01 Jan 2024 09:" + minute + ":00 +0000\n"
            + "\n"
            + body + "\n"
            + "\n"
        )
    path.write_bytes("".join(parts).encode("utf-8"))


def test_ac_cpipe_010_prompt_uses_layout_labels_but_locations_are_readers(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    sources_dir = tmp_path / "sources"
    sources_dir.mkdir()
    mbox = sources_dir / "t.mbox"
    _write_mbox(mbox)
    ledger_dir = tmp_path / "l"
    ledger_dir.mkdir()

    source = types.SimpleNamespace(
        source_id="sources/t.mbox",
        path=str(mbox),
        media_type="application/mbox",
        content_hash=hashlib.sha256(mbox.read_bytes()).hexdigest(),
    )

    fact_reply = {"facts": [{"kind": "entity", "entity_type": "action_item",
                             "entity_name": "Launch plan", "quote": QUOTE,
                             "confidence": 0.9}]}
    prompts = []

    def stub(*args, **kwargs):
        texts = [a for a in args if isinstance(a, str)]
        for key in ("system", "user", "prompt", "system_prompt", "user_prompt"):
            if isinstance(kwargs.get(key), str):
                texts.append(kwargs[key])
        prompts.extend(texts)
        schema = None
        for a in args:
            if isinstance(a, dict):
                schema = a
                break
        if schema is None and isinstance(kwargs.get("schema"), dict):
            schema = kwargs["schema"]
        required = list((schema or {}).get("required", []))
        if "facts" in required and any(QUOTE in t for t in texts):
            return copy.deepcopy(fact_reply)
        return {name: [] for name in required}

    result = conversation_pipeline.build_conversations(
        [source], model="m", call=stub, ledger_dir=str(ledger_dir))

    assert any(QUOTE in p for p in prompts), "the extraction prompt never held message 12's text"
    assert not any("message 12" in p for p in prompts)

    batches = list(field(result, "batches"))
    provenance = []
    for batch in batches:
        provenance.extend(list(field(batch, "provenance")))
    assert any(field(r, "quote") == QUOTE and field(r, "location") == "message 12"
               for r in provenance), provenance

    email_reader = _tool_module("email-reader")
    conversations = email_reader.read_email(str(mbox), "sources/t.mbox", repo_root=str(tmp_path))
    expected_ids = [field(m, "message_id")
                    for c in conversations for m in field(c, "messages")
                    if field(m, "location") == "message 12"]
    assert len(expected_ids) == 1
    expected_id = expected_ids[0]

    fact_batches = [b for b in batches if field(b, "entity") == "fact"]
    assert fact_batches
    found = []
    for b in fact_batches:
        columns = list(field(b, "columns"))
        qi = columns.index("quote")
        mi = columns.index("message_id")
        for row in field(b, "rows"):
            if row[qi] == QUOTE:
                found.append(row[mi])
    assert found, "no fact row holds the quote"
    assert all(mid == expected_id for mid in found), (found, expected_id)