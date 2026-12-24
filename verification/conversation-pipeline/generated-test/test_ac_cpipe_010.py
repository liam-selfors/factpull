# hotdocs-criterion: sha256:e894a8cc7d581857b105804293f081da552556c3bfdbfe06419133fb241bad24
import hashlib
import importlib.util
import sys
import types
from pathlib import Path

import conversation_pipeline


QUOTE = "Fred owns the launch plan"
SOURCE_ID = "sources/t.mbox"


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def _tool_dep_path(slug):
    gen = next(p for p in Path(conversation_pipeline.__file__).resolve().parents if p.name == "gen")
    base = gen / slug
    module_name = slug.replace("-", "_")
    flat = base / (module_name + ".py")
    if flat.is_file():
        return flat
    return base / module_name / "__init__.py"


def _mbox_text():
    parts = []
    for n in range(1, 14):
        if n == 12:
            body = "Fred owns the launch plan."
        else:
            body = "Note " + str(n) + "."
        parts.append(
            "From ada@x Mon Mar  3 09:00:00 2025\n"
            + "From: ada@x\n"
            + "To: bo@x\n"
            + "Subject: Plan\n"
            + "Message-ID: <m" + str(n) + "@x>\n"
            + "Date: Mon, 03 Mar 2025 09:" + str(n).zfill(2) + ":00 +0000\n"
            + "\n"
            + body + "\n"
            + "\n"
        )
    return "".join(parts)


def test_ac_cpipe_010_reader_locations_kept_out_of_prompts_but_in_provenance(tmp_path, monkeypatch):
    workspace = tmp_path / "ws"
    (workspace / "sources").mkdir(parents=True)
    mbox_path = workspace / "sources" / "t.mbox"
    mbox_path.write_bytes(_mbox_text().encode("utf-8"))
    ledger_dir = workspace / "l"
    ledger_dir.mkdir()

    # Run from the workspace so the default repo_root "." holds no gen/ and
    # every dependency comes from the tool's own copy.
    monkeypatch.chdir(workspace)

    content_hash = hashlib.sha256(mbox_path.read_bytes()).hexdigest()
    source = types.SimpleNamespace(
        source_id=SOURCE_ID,
        kind="text",
        path=str(mbox_path),
        content_hash=content_hash,
        media_type="application/mbox",
        meta={},
    )

    prompts = []

    def stub(*args, **kwargs):
        system = args[0] if len(args) > 0 else kwargs.get("system", "")
        user = args[1] if len(args) > 1 else kwargs.get("user", "")
        schema = args[2] if len(args) > 2 else kwargs.get("schema", {})
        prompts.append(str(system))
        prompts.append(str(user))
        required = list(schema.get("required", [])) if isinstance(schema, dict) else []
        if QUOTE in (str(system) + str(user)) and "facts" in required:
            return {"facts": [{"kind": "entity", "entity_type": "action_item",
                               "entity_name": "Launch plan", "quote": QUOTE,
                               "confidence": 0.9}]}
        return {name: [] for name in required}

    result = conversation_pipeline.build_conversations(
        [source], model="m", call=stub, ledger_dir=str(ledger_dir))

    # Then no prompt contains "message 12"
    assert prompts, "the stub call was never used"
    for prompt in prompts:
        assert "message 12" not in prompt, prompt

    # Collect the batches (provenance may be a one-shot iterable).
    batches = []
    for batch in field(result, "batches"):
        batches.append({
            "entity": field(batch, "entity"),
            "columns": list(field(batch, "columns")),
            "rows": [list(r) for r in field(batch, "rows")],
            "provenance": list(field(batch, "provenance")),
        })

    # And a ProvenanceRow with the quote located at "message 12"
    matching = []
    for batch in batches:
        for row in batch["provenance"]:
            if field(row, "quote") == QUOTE and field(row, "location") == "message 12":
                matching.append(row)
    assert matching, [
        (field(r, "quote"), field(r, "location")) for b in batches for r in b["provenance"]
    ]

    # And the fact's message_id is that of message 12 as email-reader gives it
    email_reader = load_module(_tool_dep_path("email-reader"), "email_reader")
    conversations = email_reader.read_email(str(mbox_path), SOURCE_ID, repo_root=str(workspace))
    expected_ids = [
        field(m, "message_id")
        for c in conversations
        for m in field(c, "messages")
        if field(m, "location") == "message 12"
    ]
    assert len(expected_ids) == 1
    expected_id = expected_ids[0]

    fact_message_ids = []
    for batch in batches:
        columns = batch["columns"]
        if "quote" in columns and "message_id" in columns:
            qi = columns.index("quote")
            mi = columns.index("message_id")
            for row in batch["rows"]:
                if row[qi] == QUOTE:
                    fact_message_ids.append(row[mi])
    assert fact_message_ids, "no fact row holds the quote"
    assert expected_id in fact_message_ids, (expected_id, fact_message_ids)