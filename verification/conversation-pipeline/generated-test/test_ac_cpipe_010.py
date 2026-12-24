# hotdocs-criterion: sha256:2228c6048a2866683555499b85395e1424182c3f94830f0e93b8cc910b29b042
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


def _gen_dir():
    return next(p for p in Path(conversation_pipeline.__file__).resolve().parents if p.name == "gen")


def _load_dep(slug):
    module_name = slug.replace("-", "_")
    base = _gen_dir() / slug
    flat = base / (module_name + ".py")
    path = flat if flat.is_file() else base / module_name / "__init__.py"
    existing = sys.modules.get(module_name)
    if existing is not None and getattr(existing, "__file__", None):
        if Path(existing.__file__).resolve() == path.resolve():
            return existing
    return load_module(str(path), module_name)


def _write_mbox(path):
    parts = []
    for n in range(1, 14):
        body = QUOTE + "." if n == 12 else "Note " + str(n) + "."
        parts.append(
            "From ada@x Mon Jan  1 10:00:00 2024\n"
            + "From: ada@x\n"
            + "To: team@x\n"
            + "Subject: Notes\n"
            + "Date: Mon, 01 Jan 2024 10:" + str(n).zfill(2) + ":00 +0000\n"
            + "Message-ID: <m" + str(n) + "@x>\n"
            + "Content-Type: text/plain; charset=utf-8\n"
            + "\n"
            + body + "\n"
            + "\n"
        )
    data = "".join(parts).encode("utf-8")
    with open(path, "wb") as fh:
        fh.write(data)
    return data


def test_ac_cpipe_010_reader_locations_kept_out_of_prompts_but_in_provenance(tmp_path, monkeypatch):
    workspace = tmp_path / "ws"
    (workspace / "sources").mkdir(parents=True)
    ledger_dir = workspace / "l"
    ledger_dir.mkdir()
    mbox_path = workspace / "sources" / "t.mbox"
    data = _write_mbox(str(mbox_path))
    monkeypatch.chdir(str(workspace))

    prompts = []

    def stub(system, user, schema, *, model=None, cache_dir=None, **kwargs):
        prompts.append((system, user))
        required = list(schema.get("required", [])) if isinstance(schema, dict) else []
        if QUOTE in str(user) and required == ["facts"]:
            return {"facts": [{"kind": "entity", "entity_type": "action_item",
                               "entity_name": "Launch plan", "quote": QUOTE,
                               "confidence": 0.9}]}
        return {name: [] for name in required}

    source = types.SimpleNamespace(
        source_id="sources/t.mbox",
        path=str(mbox_path.resolve()),
        media_type="application/mbox",
        content_hash=hashlib.sha256(data).hexdigest(),
        kind="text",
        meta={},
    )

    result = conversation_pipeline.build_conversations(
        [source], model="m", call=stub, ledger_dir=str(ledger_dir))

    # The model was called, and no prompt carries the reader's counted location.
    assert prompts, "the stub call was never used"
    for system, user in prompts:
        assert "message 12" not in str(system)
        assert "message 12" not in str(user)

    # Expected message id of message 12, as email-reader gives it.
    email_reader = _load_dep("email-reader")
    convs = email_reader.read_email(str(mbox_path.resolve()), "sources/t.mbox")
    msg12_ids = [field(m, "message_id") for c in convs for m in field(c, "messages")
                 if field(m, "location") == "message 12"]
    assert len(msg12_ids) == 1
    msg12_id = msg12_ids[0]

    batches = list(field(result, "batches"))
    found_prov = False
    fact_message_ids = []
    for batch in batches:
        prov = list(field(batch, "provenance"))
        for row in prov:
            if field(row, "quote") == QUOTE and field(row, "location") == "message 12":
                found_prov = True
        if field(batch, "entity") == "fact":
            columns = list(field(batch, "columns"))
            q_i = columns.index("quote")
            m_i = columns.index("message_id")
            for r in field(batch, "rows"):
                if r[q_i] == QUOTE:
                    fact_message_ids.append(r[m_i])

    assert found_prov, "no ProvenanceRow with the quote at location 'message 12'"
    assert fact_message_ids, "no fact row holds the quote"
    assert all(mid == msg12_id for mid in fact_message_ids)