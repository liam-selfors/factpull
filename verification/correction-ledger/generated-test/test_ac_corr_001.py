# hotdocs-criterion: sha256:066ed1c0220a1b96f255717ef28b7151ffaf5534ddda8f34284f7bb0baeafbfd
import hashlib
import json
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


def names_line_2(message, ledger_dir):
    rest = message.replace(str(ledger_dir), "")
    rest = rest.replace("corrections.jsonl", "")
    return re.search(r"(?<!\d)2(?!\d)", rest) is not None


def test_correction_id_hash_and_identity():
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

    other = correction_ledger.correction_id(t, "source_wrong", "1000", "person:ann")
    assert got != other

    t2 = dict(reversed(list(make_target().items())))
    assert list(t2.keys()) == list(reversed(list(t.keys())))
    assert correction_ledger.correction_id(t2, "source_wrong", "1000", "person:liam") == got


def test_read_empty_directory(tmp_path):
    d = tmp_path / "ledger"
    d.mkdir()
    assert correction_ledger.read(str(d)) == []
    assert not (d / "corrections.jsonl").exists()


def test_append_read_and_in_force(tmp_path):
    d = tmp_path / "ledger"
    d.mkdir()
    r1 = make_r1()
    correction_ledger.append(str(d), [r1])
    text = (d / "corrections.jsonl").read_text(encoding="utf-8")
    assert text == json.dumps(make_r1(), ensure_ascii=False, sort_keys=True) + "\n"
    assert correction_ledger.read(str(d)) == [make_r1()]

    w1 = make_r1()
    w1["action"] = "withdrawn"
    w1["at"] = "2026-12-26T11:00:00Z"
    correction_ledger.append(str(d), [w1])
    assert correction_ledger.in_force(correction_ledger.read(str(d))) == []

    r2 = make_r1()
    r2["at"] = "2026-12-26T12:00:00Z"
    correction_ledger.append(str(d), [r2])
    assert correction_ledger.in_force(correction_ledger.read(str(d))) == [r2]


def test_read_rejects_non_object_line(tmp_path):
    d = tmp_path / "ledger"
    d.mkdir()
    first = json.dumps(make_r1(), ensure_ascii=False, sort_keys=True)
    (d / "corrections.jsonl").write_text(first + "\n" + "[1, 2]" + "\n", encoding="utf-8")
    with pytest.raises(correction_ledger.CorrectionError) as info:
        correction_ledger.read(str(d))
    message = str(info.value)
    assert "corrections.jsonl" in message
    assert names_line_2(message, d)


def test_read_rejects_object_missing_fields(tmp_path):
    d = tmp_path / "ledger"
    d.mkdir()
    first = json.dumps(make_r1(), ensure_ascii=False, sort_keys=True)
    (d / "corrections.jsonl").write_text(first + "\n" + '{"correction_id": "x9"}' + "\n", encoding="utf-8")
    with pytest.raises(correction_ledger.CorrectionError) as info:
        correction_ledger.read(str(d))
    message = str(info.value)
    assert names_line_2(message, d)


def test_append_keeps_non_ascii_as_is(tmp_path):
    e = tmp_path / "ledger_e"
    e.mkdir()
    r3 = make_r1()
    r3["target"]["quote"] = "Café Alder is 10,000."
    correction_ledger.append(str(e), [r3])
    text = (e / "corrections.jsonl").read_text(encoding="utf-8")
    assert "Café" in text
    assert "\\u00e9" not in text