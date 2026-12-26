# hotdocs-criterion: sha256:c8907faafd81275c4beeb30eeffdfdf67dffd68afc4c293f2d2c9beb902029a9
import json
import os

import pytest

import claim_identity


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def line_of(record):
    return json.dumps(record, ensure_ascii=False, sort_keys=True) + "\n"


def make_ledger_dir(tmp_path):
    d = tmp_path / "ledger"
    d.mkdir()
    text = ""
    for cid in ("g", "h", "k"):
        text += line_of(
            {
                "observation_id": "obs-" + cid,
                "claim_id": cid,
                "claim_key": "entity|company|" + cid,
                "rule": "new",
                "matched": None,
            }
        )
    (d / "claims.jsonl").write_text(text, encoding="utf-8")
    return d


def group_path(d):
    return d / "groups.jsonl"


def read_group_text(d):
    return group_path(d).read_text(encoding="utf-8")


def parsed_lines(text):
    return [json.loads(x) for x in text.splitlines() if x.strip()]


def test_join_then_undo(tmp_path):
    d = make_ledger_dir(tmp_path)
    assert not group_path(d).exists()

    result = claim_identity.name_groups([["g"], ["h"], ["k"]], str(d), now="t1")
    assert dict(result) == {"g": "g", "h": "h", "k": "k"}
    assert not group_path(d).exists()

    result = claim_identity.name_groups([["h", "g"], ["k"]], str(d), now="t2")
    assert dict(result) == {"h": "g", "g": "g", "k": "k"}
    text_t2 = read_group_text(d)
    assert parsed_lines(text_t2) == [{"at": "t2", "claim_id": "h", "group": "g"}]
    assert text_t2 == line_of({"at": "t2", "claim_id": "h", "group": "g"})

    result = claim_identity.name_groups([["g"], ["h"], ["k"]], str(d), now="t3")
    assert dict(result) == {"g": "g", "h": "h", "k": "k"}
    text_t3 = read_group_text(d)
    assert text_t3.startswith(text_t2)
    added = text_t3[len(text_t2):]
    assert parsed_lines(added) == [{"at": "t3", "claim_id": "h", "group": "h"}]
    assert added == line_of({"at": "t3", "claim_id": "h", "group": "h"})


def test_unobserved_name_is_kept(tmp_path):
    d = make_ledger_dir(tmp_path)
    original = line_of({"at": "t2", "claim_id": "h", "group": "g"})
    group_path(d).write_text(original, encoding="utf-8")

    result = claim_identity.name_groups([["h"], ["k"]], str(d), now="t4")
    assert dict(result) == {"h": "g", "k": "k"}
    assert read_group_text(d) == original


def test_part_older_keeps_name_other_takes_own(tmp_path):
    d = make_ledger_dir(tmp_path)
    original = line_of({"at": "t0", "claim_id": "h", "group": "g"}) + line_of(
        {"at": "t0", "claim_id": "k", "group": "g"}
    )
    group_path(d).write_text(original, encoding="utf-8")

    result = claim_identity.name_groups([["k"], ["h"]], str(d), now="t5")
    assert dict(result) == {"h": "g", "k": "k"}
    text = read_group_text(d)
    assert text.startswith(original)
    added = text[len(original):]
    assert parsed_lines(added) == [{"at": "t5", "claim_id": "k", "group": "k"}]
    assert added == line_of({"at": "t5", "claim_id": "k", "group": "k"})


def test_unregistered_id_raises(tmp_path):
    d = make_ledger_dir(tmp_path)
    with pytest.raises(claim_identity.RegistryError) as info:
        claim_identity.name_groups([["x"]], str(d), now="t6")
    assert str(info.value).endswith("claim x is not registered")


def test_cut_off_last_line_is_removed(tmp_path, capsys):
    d = make_ledger_dir(tmp_path)
    group_path(d).write_text('{"at": "t2", "claim', encoding="utf-8")
    capsys.readouterr()

    result = claim_identity.name_groups([["g"], ["h"], ["k"]], str(d), now="t7")
    assert dict(result) == {"g": "g", "h": "h", "k": "k"}
    if group_path(d).exists():
        assert read_group_text(d) == ""
    captured = capsys.readouterr()
    assert captured.out == ""
    assert captured.err == ""