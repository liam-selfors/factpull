# hotdocs-criterion: sha256:fb04998e0e45272d59aa3f896e673cba32e9b59018f110c2d6b0475cfe03d7cd
import copy
import hashlib
import json
import os
import re

import pytest

import correction_ledger


T = {
    "kind": "statement",
    "source_id": "b.eml",
    "message_id": "m2",
    "quote": "The Alder contract is 10,000.",
    "stated_value": "10000",
    "entity_name": "Alder",
    "attribute": "value",
    "entity_type": None,
}

R1 = {
    "correction_id": "x1",
    "at": "2026-12-26T10:00:00Z",
    "action": "corrected",
    "actor": "person:liam",
    "note": "per invoice",
    "verb": "source_wrong",
    "target": T,
    "value": "1000",
}


def _expected_id(target, verb, value, actor):
    text = "correction|" + json.dumps([target, verb, value, actor], sort_keys=True, ensure_ascii=False)
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


def _ledger_file(d):
    return os.path.join(str(d), "corrections.jsonl")


def test_correction_id_hash_actor_and_key_order():
    target = copy.deepcopy(T)
    cid = correction_ledger.correction_id(target, "source_wrong", "1000", "person:liam")
    assert cid == _expected_id(T, "source_wrong", "1000", "person:liam")
    assert len(cid) == 16
    assert re.fullmatch(r"[0-9a-f]{16}", cid)

    other = correction_ledger.correction_id(copy.deepcopy(T), "source_wrong", "1000", "person:ann")
    assert other != cid

    t2 = {}
    for key in reversed(list(T.keys())):
        t2[key] = T[key]
    assert list(t2.keys()) == list(reversed(list(T.keys())))
    assert correction_ledger.correction_id(t2, "source_wrong", "1000", "person:liam") == cid


def test_read_append_and_in_force(tmp_path):
    d = tmp_path / "d"
    d.mkdir()

    assert correction_ledger.read(str(d)) == []
    assert not os.path.exists(_ledger_file(d))

    r1 = copy.deepcopy(R1)
    correction_ledger.append(str(d), [r1])
    with open(_ledger_file(d), "r", encoding="utf-8", newline="") as fh:
        text = fh.read()
    assert text == json.dumps(R1, ensure_ascii=False, sort_keys=True) + "\n"
    assert correction_ledger.read(str(d)) == [R1]

    w1 = copy.deepcopy(R1)
    w1["action"] = "withdrawn"
    w1["at"] = "2026-12-26T11:00:00Z"
    correction_ledger.append(str(d), [w1])
    assert correction_ledger.in_force(correction_ledger.read(str(d))) == []

    r2 = copy.deepcopy(R1)
    r2["at"] = "2026-12-26T12:00:00Z"
    correction_ledger.append(str(d), [r2])
    assert correction_ledger.in_force(correction_ledger.read(str(d))) == [r2]


def _names_line_2(message):
    return re.search(r"line\D{0,3}2\b", message, re.IGNORECASE) is not None


def test_read_rejects_non_object_line(tmp_path):
    d = tmp_path / "d"
    d.mkdir()
    with open(_ledger_file(d), "w", encoding="utf-8", newline="") as fh:
        fh.write(json.dumps(R1, ensure_ascii=False, sort_keys=True) + "\n")
        fh.write("[1, 2]\n")
    with pytest.raises(correction_ledger.CorrectionError) as info:
        correction_ledger.read(str(d))
    message = str(info.value)
    assert "corrections.jsonl" in message
    assert _names_line_2(message), message


def test_read_rejects_object_missing_fields(tmp_path):
    d = tmp_path / "d"
    d.mkdir()
    with open(_ledger_file(d), "w", encoding="utf-8", newline="") as fh:
        fh.write(json.dumps(R1, ensure_ascii=False, sort_keys=True) + "\n")
        fh.write('{"correction_id": "x9"}\n')
    with pytest.raises(correction_ledger.CorrectionError) as info:
        correction_ledger.read(str(d))
    message = str(info.value)
    assert _names_line_2(message), message


def test_append_keeps_non_ascii_as_is(tmp_path):
    e = tmp_path / "e"
    e.mkdir()
    r3 = copy.deepcopy(R1)
    r3["target"]["quote"] = "Café Alder is 10,000."
    correction_ledger.append(str(e), [r3])
    with open(_ledger_file(e), "r", encoding="utf-8") as fh:
        text = fh.read()
    assert "Café" in text
    assert "\\u00e9" not in text