# hotdocs-criterion: sha256:61e8aa293c2865ea7abcb2d622bac91ba48e68c435377450a1ccfcd3fb7e7cfc
import copy
import json
import os
import re
import types

import conversation_pipeline


VTT = "WEBVTT\n\n00:00:01.000 --> 00:00:02.000\n<v Ada>Fred owns the plan.\n"

FACT_REPLY = {"facts": [{"kind": "entity", "entity_type": "action_item", "entity_name": "Prepare plan",
                         "quote": "Fred owns the plan", "confidence": 0.9}]}


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def make_source(tmp_path_factory):
    src_dir = tmp_path_factory.mktemp("srcfiles")
    path = src_dir / "b.vtt"
    path.write_bytes(VTT.encode("utf-8"))
    return types.SimpleNamespace(source_id="sources/b.vtt", path=str(path), media_type="text/vtt",
                                 content_hash="h")


def make_stub(replies_after_first=None):
    calls = []

    def stub(system, user, schema, *args, **kwargs):
        calls.append({"system": system, "user": user, "schema": schema, "args": args, "kwargs": dict(kwargs),
                      "model": kwargs.get("model"), "cache_dir": kwargs.get("cache_dir")})
        if replies_after_first is not None and len(calls) > 1:
            return copy.deepcopy(replies_after_first)
        return copy.deepcopy(FACT_REPLY)

    return stub, calls


def entity_type_names(model):
    return [field(et, "name") for et in field(model, "entity_types")]


def test_ac_cpipe_004_two_passes_with_ledger(tmp_path_factory):
    source = make_source(tmp_path_factory)
    d = tmp_path_factory.mktemp("d")
    stub, calls = make_stub()

    result = conversation_pipeline.build_conversations(
        [source], model="m", call=stub, cache_dir=str(d / "llm"), passes=2, ledger_dir=str(d / "led"),
        now="2026-12-09T11:00:00Z")

    assert len(calls) == 2
    assert [c["cache_dir"] for c in calls] == [str(d / "llm"), os.path.join(str(d / "llm"), "pass-2")]

    assert field(result, "facts") == 1
    ledger = field(result, "ledger")
    assert ledger is not None
    assert field(ledger, "runs_added") == 2
    assert field(ledger, "observations_added") == 2
    assert field(ledger, "open") == 0
    assert dict(field(ledger, "open_by_kind")) == {}

    names = entity_type_names(field(result, "model"))
    for name in ("message", "action_item", "extraction_run", "open_discrepancy"):
        assert name in names, name

    runs_file = d / "led" / "runs.jsonl"
    assert runs_file.is_file()
    runs = [json.loads(line) for line in runs_file.read_text(encoding="utf-8").splitlines() if line.strip()]
    assert len(runs) == 2
    assert sorted(r["pass_no"] for r in runs) == [1, 2]
    pv = conversation_pipeline.prompt_version()
    for r in runs:
        assert r["prompt_version"] == pv


def test_ac_cpipe_004_unstable_second_pass(tmp_path_factory):
    source = make_source(tmp_path_factory)
    e = tmp_path_factory.mktemp("e")
    stub, calls = make_stub(replies_after_first={"facts": []})

    result = conversation_pipeline.build_conversations(
        [source], model="m", call=stub, passes=2, ledger_dir=str(e / "led"), now="2026-12-09T11:00:00Z")

    assert field(result, "facts") == 1
    ledger = field(result, "ledger")
    assert ledger is not None
    assert field(ledger, "open") == 1
    assert dict(field(ledger, "open_by_kind")) == {"unstable": 1}

    result2 = conversation_pipeline.build_conversations([source], model="m", call=stub)
    assert field(result2, "ledger") is None


def test_ac_cpipe_004_prompt_version():
    a = conversation_pipeline.prompt_version()
    b = conversation_pipeline.prompt_version()
    assert isinstance(a, str)
    assert re.fullmatch(r"[0-9a-f]{12}", a)
    assert a == b