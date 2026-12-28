# hotdocs-criterion: sha256:eadc0f42b0fbfb42262859e0f557ff4fd7ac158818d5adaa13b1180f3a3255e8
import copy
import hashlib
import json
import os
import re

import pytest

import correction_ledger


def make_target():
    return {
        "kind": "statement",
        "source_id": "b.eml",
        "message_id": "m2",
        "quote": "The Alder contract is 10,000.",
        "stated_value": "10000",
        "entity_name": "Alder",
        "attribute": "value",
        "entity_type": None,
    }


def make_r1():
    return {
        "correction_id": "x1",
        "at": "2026-12-26T10:00:00Z",
        "action": "corrected",
        "actor": "person:liam",
        "note": "per invoice",
        "verb": "source_wrong",
        "target": make_target(),
        "value": "1000",
    }


def ledger_file(d):
    return os.path.join(str(d), "corrections.jsonl")


def names_line_2(message, d):
    stripped = message.replace(str(d), "")
    return re.search(r"(?<!\d)2(?!\d)", stripped) is not None


def test_correction_id_is_hash_of_content_and_person():
    t = make_target()
    expected = hashlib.sha256(
        (
            "correction|"
            + json.dumps([t, "source_wrong", "1000", "person:liam"], sort_keys=True, ensure_ascii=False)
        ).encode("utf-8")
    ).hexdigest()[:16]
    got = correction_ledger.correction_id(t, "source_wrong", "1000", "person:liam")
    assert got == expected
    assert re.fullmatch(r"[0-9a-f]{16}", got)

    other = correction_ledger.correction_id(make_target(), "source_wrong", "1000", "person:ann")
    assert other != got

    t2 = dict(reversed(list(make_target().items())))
    assert list(t2.keys()) != list(t.keys())
    assert correction_ledger.correction_id(t2, "source_wrong", "1000", "person:liam") == got


def test_read_append_and_in_force(tmp_path):
    d = tmp_path / "d"
    d.mkdir()
    assert correction_ledger.read(str(d)) == []
    assert not os.path.exists(ledger_file(d))

    r1 = make_r1()
    correction_ledger.append(str(d), [copy.deepcopy(r1)])
    with open(ledger_file(d), "rb") as fh:
        text = fh.read().decode("utf-8")
    assert text == json.dumps(r1, ensure_ascii=False, sort_keys=True) + "\n"
    assert correction_ledger.read(str(d)) == [r1]

    w1 = make_r1()
    w1["action"] = "withdrawn"
    w1["at"] = "2026-12-26T11:00:00Z"
    correction_ledger.append(str(d), [copy.deepcopy(w1)])
    assert correction_ledger.in_force(correction_ledger.read(str(d))) == []

    r2 = make_r1()
    r2["at"] = "2026-12-26T12:00:00Z"
    correction_ledger.append(str(d), [copy.deepcopy(r2)])
    assert correction_ledger.in_force(correction_ledger.read(str(d))) == [r2]

    with open(ledger_file(d), "rb") as fh:
        lines = fh.read().decode("utf-8").split("\n")
    assert lines == [
        json.dumps(r1, ensure_ascii=False, sort_keys=True),
        json.dumps(w1, ensure_ascii=False, sort_keys=True),
        json.dumps(r2, ensure_ascii=False, sort_keys=True),
        "",
    ]


def test_read_rejects_non_object_line(tmp_path):
    d = tmp_path / "bad1"
    d.mkdir()
    with open(ledger_file(d), "w", encoding="utf-8") as fh:
        fh.write(json.dumps(make_r1(), ensure_ascii=False, sort_keys=True) + "\n")
        fh.write("[1, 2]\n")
    with pytest.raises(correction_ledger.CorrectionError) as exc:
        correction_ledger.read(str(d))
    message = str(exc.value)
    assert "corrections.jsonl" in message
    assert names_line_2(message, d)


def test_read_rejects_object_missing_fields(tmp_path):
    d = tmp_path / "bad2"
    d.mkdir()
    with open(ledger_file(d), "w", encoding="utf-8") as fh:
        fh.write(json.dumps(make_r1(), ensure_ascii=False, sort_keys=True) + "\n")
        fh.write('{"correction_id": "x9"}\n')
    with pytest.raises(correction_ledger.CorrectionError) as exc:
        correction_ledger.read(str(d))
    assert names_line_2(str(exc.value), d)


def test_append_writes_non_ascii_as_is(tmp_path):
    e = tmp_path / "e"
    e.mkdir()
    r3 = make_r1()
    r3["target"]["quote"] = "Café Alder is 10,000."
    correction_ledger.append(str(e), [r3])
    with open(ledger_file(e), "rb") as fh:
        text = fh.read().decode("utf-8")
    assert "Café" in text
    assert "\\u00e9" not in text