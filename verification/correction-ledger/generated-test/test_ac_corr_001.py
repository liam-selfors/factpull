# hotdocs-criterion: sha256:d80e18792f9964b24c47ebb5fd1c350d750f84a3ee03d72d7db6a35aaa8325d6
import copy
import hashlib
import json
import re

import pytest

import correction_ledger


def make_target():
    return {
        "kind": "statement",
        "source_id": "b.eml",
        "claim_id": "c1",
        "message_id": "m2",
        "stated_value": "10000",
        "quote": "The Alder contract is 10,000.",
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


def expected_id(target, verb, value, actor):
    text = "correction|" + json.dumps(
        [target, verb, value, actor], sort_keys=True, ensure_ascii=False
    )
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


def test_correction_id_formula_actor_and_key_order():
    t = make_target()
    got = correction_ledger.correction_id(copy.deepcopy(t), "source_wrong", "1000", "person:liam")
    assert got == expected_id(t, "source_wrong", "1000", "person:liam")
    assert len(got) == 16
    assert re.fullmatch(r"[0-9a-f]{16}", got)

    other = correction_ledger.correction_id(copy.deepcopy(t), "source_wrong", "1000", "person:ann")
    assert got != other

    t2 = {}
    for k in reversed(list(t.keys())):
        t2[k] = t[k]
    assert list(t2.keys()) != list(t.keys())
    got2 = correction_ledger.correction_id(t2, "source_wrong", "1000", "person:liam")
    assert got2 == got


def test_read_append_in_force(tmp_path):
    d = tmp_path / "ledger"
    d.mkdir()
    path = d / "corrections.jsonl"

    assert correction_ledger.read(str(d)) == []
    assert not path.exists()

    r1 = make_r1()
    correction_ledger.append(str(d), [copy.deepcopy(r1)])
    expected_text = json.dumps(r1, ensure_ascii=False, sort_keys=True) + "\n"
    assert path.read_text(encoding="utf-8") == expected_text
    assert correction_ledger.read(str(d)) == [r1]

    w1 = make_r1()
    w1["action"] = "withdrawn"
    w1["at"] = "2026-12-26T11:00:00Z"
    correction_ledger.append(str(d), [copy.deepcopy(w1)])
    assert list(correction_ledger.in_force(correction_ledger.read(str(d)))) == []

    r2 = make_r1()
    r2["at"] = "2026-12-26T12:00:00Z"
    correction_ledger.append(str(d), [copy.deepcopy(r2)])
    assert list(correction_ledger.in_force(correction_ledger.read(str(d)))) == [r2]

    # append only: earlier lines unchanged
    lines = path.read_text(encoding="utf-8").split("\n")
    assert lines[0] + "\n" == expected_text
    assert len([ln for ln in lines if ln]) == 3


def _names_line_2(message):
    return re.search(r"(?<!\d)2(?!\d)", message) is not None


def test_read_rejects_non_object_line(tmp_path):
    d = tmp_path / "ledger"
    d.mkdir()
    path = d / "corrections.jsonl"
    first = json.dumps(make_r1(), ensure_ascii=False, sort_keys=True)
    path.write_text(first + "\n" + "[1, 2]" + "\n", encoding="utf-8")
    with pytest.raises(correction_ledger.CorrectionError) as info:
        correction_ledger.read(str(d))
    message = str(info.value)
    assert "corrections.jsonl" in message
    assert "line 2" in message or _names_line_2(message.replace("[1, 2]", ""))


def test_read_rejects_object_missing_fields(tmp_path):
    d = tmp_path / "ledger"
    d.mkdir()
    path = d / "corrections.jsonl"
    first = json.dumps(make_r1(), ensure_ascii=False, sort_keys=True)
    path.write_text(first + "\n" + '{"correction_id": "x9"}' + "\n", encoding="utf-8")
    with pytest.raises(correction_ledger.CorrectionError) as info:
        correction_ledger.read(str(d))
    message = str(info.value)
    assert "line 2" in message or _names_line_2(message)


def test_append_keeps_non_ascii(tmp_path):
    e = tmp_path / "e"
    e.mkdir()
    r3 = make_r1()
    r3["target"]["quote"] = "Café Alder is 10,000."
    correction_ledger.append(str(e), [copy.deepcopy(r3)])
    raw = (e / "corrections.jsonl").read_bytes()
    text = raw.decode("utf-8")
    assert "Café" in text
    assert "\\u00e9" not in text
    assert correction_ledger.read(str(e)) == [r3]