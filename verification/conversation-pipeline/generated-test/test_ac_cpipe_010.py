# hotdocs-criterion: sha256:18c596f8c5152022b3b7118258b8944fc4da293f0cb0bf190feaf601dc81ed3f
import hashlib
import os
import types

import conversation_pipeline


QUOTE = "Fred owns the launch plan"


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _write_mbox(path):
    parts = []
    for n in range(1, 14):
        body = "Fred owns the launch plan." if n == 12 else "Note " + str(n) + "."
        parts.append(
            "From ada@x Thu Jan  1 00:00:00 2026\n"
            + "From: ada@x\n"
            + "Message-ID: <m" + str(n) + "@x>\n"
            + "Subject: Plan\n"
            + "\n"
            + body + "\n"
            + "\n"
        )
    with open(path, "w", encoding="utf-8") as f:
        f.write("".join(parts))


def test_ac_cpipe_010_reader_locations_kept_out_of_prompts(tmp_path):
    os.makedirs(tmp_path / "sources")
    mbox_path = tmp_path / "sources" / "t.mbox"
    _write_mbox(str(mbox_path))
    ledger_dir = tmp_path / "l"
    os.makedirs(ledger_dir)

    with open(mbox_path, "rb") as f:
        content_hash = hashlib.sha256(f.read()).hexdigest()

    source = types.SimpleNamespace(
        source_id="sources/t.mbox",
        path=str(mbox_path.resolve()),
        media_type="application/mbox",
        content_hash=content_hash,
        kind="text",
        meta={},
    )

    prompts = []

    def stub(*args, **kwargs):
        texts = [a for a in args if isinstance(a, str)]
        texts += [v for k, v in kwargs.items() if isinstance(v, str) and k not in ("model", "cache_dir")]
        prompts.extend(texts)
        schema = None
        for a in args:
            if isinstance(a, dict):
                schema = a
        if schema is None:
            schema = kwargs.get("schema") or {}
        if any(QUOTE in t for t in texts):
            return {"facts": [{"kind": "entity", "entity_type": "action_item",
                               "entity_name": "Launch plan", "quote": QUOTE,
                               "confidence": 0.9}]}
        return {name: [] for name in schema.get("required", [])}

    result = conversation_pipeline.build_conversations(
        [source], model="m", call=stub, ledger_dir=str(ledger_dir))

    assert prompts, "the stub call was never used"
    assert any(QUOTE in p for p in prompts)
    for p in prompts:
        assert "message 12" not in p

    batches = list(field(result, "batches"))
    all_rows = []
    fact_batches = []
    for b in batches:
        prov = list(field(b, "provenance"))
        all_rows.extend(prov)
        if field(b, "entity") == "fact":
            fact_batches.append(b)

    matching = [r for r in all_rows
                if field(r, "quote") == QUOTE and field(r, "location") == "message 12"]
    assert matching, "no provenance row with the quote at location message 12"

    assert fact_batches, "no fact batch"
    found = False
    for b in fact_batches:
        cols = list(field(b, "columns"))
        qi = cols.index("quote")
        mi = cols.index("message_id")
        for row in field(b, "rows"):
            if row[qi] == QUOTE:
                found = True
                assert row[mi] == "<m12@x>"
    assert found, "the fact row was not found"