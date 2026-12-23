# hotdocs-criterion: sha256:4ab3fdb14c325a4fee7459f55ed4f8315ed8ade1c8238207d6310dced286f2ea
import hashlib
import json
import os

import scan_task


SOURCES = {
    "customers.csv": ("table", b"customer_id,name\n1,Ada\n2,Bob\n"),
    "orders.json": ("tree", b'[{"order_id": 1, "customer_id": 1}]\n'),
    "app.log": ("log", b"2001-03-30 09:14:02,120 INFO deal D-101 approved\n"),
    "memo.md": ("text", b"# Memo\n\nAcme Corp hired Jane Doe as CFO.\n"),
}


def _make_built_workspace(tmp_path):
    ws = tmp_path / "ws"
    ws.mkdir()
    repo_root = tmp_path / "empty_repo_root"
    repo_root.mkdir()

    rc = scan_task.main(["init", str(ws)], repo_root=str(repo_root))
    assert rc == 0
    assert (ws / "factpull.toml").is_file()
    sources_dir = ws / "sources"
    sources_dir.mkdir(exist_ok=True)

    state = {}
    for name, (_kind, data) in SOURCES.items():
        (sources_dir / name).write_bytes(data)
        state["sources/" + name] = hashlib.sha256(data).hexdigest()

    # Simulate a completed build: the state file records each source's hash,
    # in the documented state file format.
    state_path = ws / ".factpull" / "state.json"
    os.makedirs(str(state_path.parent), exist_ok=True)
    state_path.write_bytes(
        (json.dumps(state, indent=2, sort_keys=True) + "\n").encode("utf-8")
    )
    return ws, repo_root


def test_cs_read_002_rescan_reports_every_source_unchanged(tmp_path, capsys):
    ws, repo_root = _make_built_workspace(tmp_path)
    capsys.readouterr()

    rc = scan_task.main(["scan", "--workspace", str(ws)], repo_root=str(repo_root))
    out = capsys.readouterr().out
    assert rc == 0, out

    lines = [line for line in out.splitlines() if line.strip()]
    source_lines = [line for line in lines if not line.startswith("removed ")]
    summary = source_lines[-1]
    source_lines = source_lines[:-1]

    expected = sorted(
        "unchanged " + kind + " sources/" + name
        for name, (kind, _data) in SOURCES.items()
    )
    # Sorted by source id
    expected_by_id = [
        "unchanged " + SOURCES[name][0] + " sources/" + name
        for name in sorted(SOURCES)
    ]
    assert sorted(source_lines) == expected
    assert source_lines == expected_by_id

    for line in source_lines:
        assert line.split(" ")[0] == "unchanged", line

    assert not any(line.startswith("removed ") for line in lines)
    assert summary == "0 new, 0 changed, " + repr(len(SOURCES)) + " unchanged, 0 removed"


def test_cs_read_002_scan_repeated_stays_unchanged(tmp_path, capsys):
    ws, repo_root = _make_built_workspace(tmp_path)
    capsys.readouterr()

    for _ in range(2):
        rc = scan_task.main(["scan", "--workspace", str(ws)], repo_root=str(repo_root))
        out = capsys.readouterr().out
        assert rc == 0, out
        lines = [line for line in out.splitlines() if line.strip()]
        per_source = lines[:-1]
        assert len(per_source) == len(SOURCES)
        for line in per_source:
            assert line.startswith("unchanged "), line
        assert lines[-1] == "0 new, 0 changed, " + repr(len(SOURCES)) + " unchanged, 0 removed"