# hotdocs-criterion: sha256:066887f78bff67688618856a312bace64ae866dbba0b77a658bf52095e6f7882
import hashlib
import json
import os

import duckdb
import pytest

import discrepancy_task


NOW_1 = "2026-12-20T12:00:00Z"
NOW_2 = "2026-12-20T13:00:00Z"


def _build_database(path):
    con = duckdb.connect(path)
    try:
        con.execute(
            "CREATE TABLE main.claim ("
            "claim_key VARCHAR, kind VARCHAR, entity_type VARCHAR, entity_name VARCHAR, "
            "subject VARCHAR, target_name VARCHAR, current_value VARCHAR, "
            "support BIGINT, runs BIGINT)"
        )
        con.execute(
            "INSERT INTO main.claim VALUES "
            "('k1', 'attribute', 'decision', 'Case', 'material', NULL, 'plastic', 2, 2), "
            "('k2', 'entity', 'risk', 'Yellow', NULL, NULL, 'true', 1, 2)"
        )
        con.execute(
            "CREATE TABLE main.discrepancy ("
            "discrepancy_id VARCHAR, kind VARCHAR, claim_key VARCHAR, status VARCHAR, "
            "observed_values VARCHAR, source_ids VARCHAR, suggested_check VARCHAR, "
            "opened_at TIMESTAMPTZ)"
        )
        con.execute(
            "INSERT INTO main.discrepancy VALUES "
            "('d1', 'value_conflict', 'k1', 'open', 'plastic / rubber', 'a.vtt, b.docx', "
            "'Values differ.', CAST('2026-12-20 10:00:00+00' AS TIMESTAMPTZ)), "
            "('d2', 'unstable', 'k2', 'open', 'true', 'a.vtt', "
            "'Seen in 1 of 2 passes.', CAST('2026-12-20 09:00:00+00' AS TIMESTAMPTZ)), "
            "('d3', 'superseded', 'k1', 'accepted', 'plastic / rubber', 'a.vtt', "
            "'Confirm.', NULL)"
        )
        con.execute(
            "CREATE TABLE main.observation ("
            "observation_id VARCHAR, source_id VARCHAR, message_id VARCHAR, "
            "location VARCHAR, quote VARCHAR, confidence DECIMAL(4,3))"
        )
        con.execute(
            "INSERT INTO main.observation VALUES "
            "('o1', 'a.vtt', 'a.vtt#3', 'chars 0-7', 'Plastic.', 0.9), "
            "('o2', 'b.docx', NULL, 'chars 5-11', 'rubber', 0.8), "
            "('o3', 'a.vtt', 'a.vtt#9', 'chars 9-15', 'yellow', 0.6)"
        )
        con.execute(
            "CREATE TABLE main.discrepancy_observation ("
            "discrepancy_id VARCHAR, observation_id VARCHAR)"
        )
        con.execute(
            "INSERT INTO main.discrepancy_observation VALUES "
            "('d1', 'o2'), ('d1', 'o1'), ('d2', 'o3'), ('d3', 'o1')"
        )
    finally:
        con.close()


@pytest.fixture
def env(tmp_path):
    workspace = tmp_path / "w"
    workspace.mkdir()
    (workspace / "factpull.toml").write_text(
        '[output]\nduckdb_path = "facts.duckdb"\n', encoding="utf-8"
    )
    _build_database(str(workspace / "facts.duckdb"))
    repo_root = tmp_path / "root"
    repo_root.mkdir()
    return str(workspace), str(repo_root)


def _ledger_dir(workspace):
    return os.path.join(workspace, ".factpull", "ledger")


def _events(workspace):
    path = os.path.join(_ledger_dir(workspace), "audit.jsonl")
    if not os.path.isfile(path):
        return []
    events = []
    with open(path, encoding="utf-8") as handle:
        for line in handle:
            if line.strip():
                events.append(json.loads(line))
    return events


def _seed_event(workspace, event):
    ledger_dir = _ledger_dir(workspace)
    os.makedirs(ledger_dir, exist_ok=True)
    with open(os.path.join(ledger_dir, "audit.jsonl"), "a", encoding="utf-8") as handle:
        handle.write(json.dumps(event, ensure_ascii=False, sort_keys=True) + "\n")


def _expected_id(discrepancy_id, action, at):
    text = discrepancy_id + "|" + action + "|" + at
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


def _resolve_d1(workspace, repo_root):
    return discrepancy_task.main(
        ["resolve", "d1", "--value", "plastic", "--note", "meeting is final",
         "--workspace", workspace],
        repo_root=repo_root,
        now=NOW_1,
    )


def _d2_opened_event():
    return {
        "event_id": _expected_id("d2", "opened", "2026-12-20T09:00:00Z"),
        "at": "2026-12-20T09:00:00Z",
        "discrepancy_id": "d2",
        "action": "opened",
        "actor": "rule:unstable",
        "note": None,
        "value": None,
        "fingerprint": "true|x",
    }


def test_event_id_is_first_16_hex_of_sha256():
    expected = _expected_id("d1", "resolved", NOW_1)
    assert len(expected) == 16
    assert discrepancy_task.event_id("d1", "resolved", NOW_1) == expected


def test_resolve_value_appends_one_event_and_confirms(env, capsys):
    workspace, repo_root = env
    assert not os.path.exists(_ledger_dir(workspace))
    capsys.readouterr()

    code = _resolve_d1(workspace, repo_root)

    out = capsys.readouterr().out
    assert code == 0
    assert out == "Recorded resolved for d1. The next build applies it.\n"
    assert _events(workspace) == [
        {
            "event_id": _expected_id("d1", "resolved", NOW_1),
            "at": NOW_1,
            "discrepancy_id": "d1",
            "action": "resolved",
            "actor": "person:cli",
            "note": "meeting is final",
            "value": "plastic",
            "fingerprint": "plastic|rubber",
        }
    ]
    assert _events(workspace)[0]["event_id"] == discrepancy_task.event_id(
        "d1", "resolved", NOW_1
    )


def test_accept_reuses_last_ledger_fingerprint(env, capsys):
    workspace, repo_root = env
    assert _resolve_d1(workspace, repo_root) == 0
    _seed_event(workspace, _d2_opened_event())
    before = _events(workspace)
    assert len(before) == 2
    capsys.readouterr()

    code = discrepancy_task.main(
        ["resolve", "d2", "--accept", "--actor", "agent:checker", "--workspace", workspace],
        repo_root=repo_root,
        now=NOW_2,
    )

    out = capsys.readouterr().out
    assert code == 0
    assert out == "Recorded accepted for d2. The next build applies it.\n"
    after = _events(workspace)
    assert len(after) == 3
    assert after[:2] == before
    last = after[-1]
    assert last["action"] == "accepted"
    assert last["actor"] == "agent:checker"
    assert last["note"] is None
    assert last["value"] is None
    assert last["fingerprint"] == "true|x"
    assert last == {
        "event_id": _expected_id("d2", "accepted", NOW_2),
        "at": NOW_2,
        "discrepancy_id": "d2",
        "action": "accepted",
        "actor": "agent:checker",
        "note": None,
        "value": None,
        "fingerprint": "true|x",
    }


def test_unknown_discrepancy_returns_1_and_appends_nothing(env, capsys):
    workspace, repo_root = env
    assert _resolve_d1(workspace, repo_root) == 0
    _seed_event(workspace, _d2_opened_event())
    assert (
        discrepancy_task.main(
            ["resolve", "d2", "--accept", "--actor", "agent:checker",
             "--workspace", workspace],
            repo_root=repo_root,
            now=NOW_2,
        )
        == 0
    )
    before = _events(workspace)
    assert len(before) == 3
    capsys.readouterr()

    code = discrepancy_task.main(
        ["resolve", "d9", "--reopen", "--workspace", workspace],
        repo_root=repo_root,
    )

    captured = capsys.readouterr()
    assert code == 1
    assert captured.err == "factpull: no discrepancy d9\n"
    assert captured.out == ""
    assert _events(workspace) == before


def test_unknown_discrepancy_on_fresh_workspace_writes_no_event(env, capsys):
    workspace, repo_root = env
    capsys.readouterr()

    code = discrepancy_task.main(
        ["resolve", "d9", "--reopen", "--workspace", workspace],
        repo_root=repo_root,
    )

    captured = capsys.readouterr()
    assert code == 1
    assert captured.err == "factpull: no discrepancy d9\n"
    assert captured.out == ""
    assert _events(workspace) == []