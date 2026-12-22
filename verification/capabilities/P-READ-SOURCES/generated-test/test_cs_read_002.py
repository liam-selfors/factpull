# hotdocs-criterion: sha256:d22a09461b691e2477c5f3eb70f36b970ff478ee8e34e5cb80c3abf6272c72f5
import hashlib
import json
import os

import factpull_cli


SOURCES = {
    "customers.csv": b"customer_id,name,email\n1,Ada,ada@example.com\n2,Bob,bob@example.com\n",
    "orders.json": b'{"orders": [{"order_id": 7, "customer_id": 1, "total": "12.50"}]}\n',
    "app.log": b"2001-03-30 09:14:02,120 INFO deal D-101 approved\n2001-03-30 09:15:00,000 WARN slow response\n",
    "memo.md": b"# Memo\n\nAcme Corp hired Jane Doe as CFO.\n",
}

EXPECTED_KINDS = {
    "sources/customers.csv": "table",
    "sources/orders.json": "tree",
    "sources/app.log": "log",
    "sources/memo.md": "text",
}


def _make_built_workspace(tmp_path, capsys):
    ws = tmp_path / "ws"
    rc = factpull_cli.main(["init", str(ws)])
    assert rc == 0
    assert (ws / "factpull.toml").is_file()
    capsys.readouterr()

    sources_dir = ws / "sources"
    sources_dir.mkdir(exist_ok=True)
    state = {}
    for name, data in SOURCES.items():
        (sources_dir / name).write_bytes(data)
        state["sources/" + name] = hashlib.sha256(data).hexdigest()

    # The state a completed build leaves behind: every source id mapped to
    # its content hash, in the documented state file format.
    state_dir = ws / ".factpull"
    state_dir.mkdir(parents=True, exist_ok=True)
    text = json.dumps(state, indent=2, sort_keys=True) + "\n"
    (state_dir / "state.json").write_bytes(text.encode("utf-8"))
    return ws


def test_rescan_after_build_reports_every_source_unchanged(tmp_path, capsys, monkeypatch):
    ws = _make_built_workspace(tmp_path, capsys)
    monkeypatch.chdir(str(ws))

    rc = factpull_cli.main(["scan", "--workspace", str(ws)])
    captured = capsys.readouterr()
    assert rc == 0, captured.err

    lines = [line for line in captured.out.splitlines() if line.strip()]
    assert lines, captured.out

    summary = lines[-1]
    source_lines = lines[:-1]

    assert summary.strip() == "0 new, 0 changed, " + str(len(SOURCES)) + " unchanged, 0 removed"

    seen = {}
    for line in source_lines:
        parts = line.split(" ", 2)
        assert len(parts) == 3, line
        status, kind, source_id = parts
        assert status != "removed", line
        assert status == "unchanged", line
        seen[source_id.strip()] = kind

    assert set(seen) == set(EXPECTED_KINDS)
    for source_id, kind in EXPECTED_KINDS.items():
        assert seen[source_id] == kind

    ids_in_order = [line.split(" ", 2)[2].strip() for line in source_lines]
    assert ids_in_order == sorted(ids_in_order)