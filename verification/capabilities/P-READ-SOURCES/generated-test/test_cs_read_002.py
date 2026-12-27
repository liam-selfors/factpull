# hotdocs-criterion: sha256:d6e38b9029dd3d08f2bd68b3b8868534708fdc029fe87b6be9b66b70110083c5
import hashlib
import json
import os
from pathlib import Path

import scan_task


def _tool_root():
    gen = next(p for p in Path(scan_task.__file__).resolve().parents if p.name == "gen")
    return str(gen.parent)


def _make_workspace(tmp_path):
    ws = tmp_path / "acme"
    ws.mkdir()
    (ws / "factpull.toml").write_text("", encoding="utf-8")
    src = ws / "sources"
    src.mkdir()
    (src / "customers.csv").write_text(
        "customer_id,name,email\n1,Ada,ada@example.com\n2,Bob,bob@example.com\n",
        encoding="utf-8",
    )
    (src / "orders.json").write_text(
        json.dumps([{"order_id": 1, "customer_id": 1}, {"order_id": 2, "customer_id": 2}]),
        encoding="utf-8",
    )
    (src / "app.log").write_text(
        "2001-03-30 09:14:02,120 INFO deal D-101 approved\n"
        "2001-03-30 09:15:00,000 WARN deal D-102 pending\n",
        encoding="utf-8",
    )
    (src / "memo.md").write_text(
        "# Memo\n\nAcme Corp hired Jane Doe as CFO.\n", encoding="utf-8"
    )
    return ws


def _record_build_state(ws):
    # A build records each source's content hash in the state file,
    # in exactly the documented format.
    state = {}
    for name in ("customers.csv", "orders.json", "app.log", "memo.md"):
        data = (ws / "sources" / name).read_bytes()
        state["sources/" + name] = hashlib.sha256(data).hexdigest()
    state_path = ws / ".factpull" / "state.json"
    state_path.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(state, indent=2, sort_keys=True) + "\n"
    state_path.write_bytes(text.encode("utf-8"))
    return sorted(state)


def test_cs_read_002_rescan_of_unchanged_built_workspace_reports_all_unchanged(
    tmp_path, capsys, monkeypatch
):
    ws = _make_workspace(tmp_path)
    source_ids = _record_build_state(ws)
    monkeypatch.chdir(str(ws))

    code = scan_task.main(["scan", "--workspace", str(ws)], repo_root=_tool_root())
    out = capsys.readouterr().out

    assert code == 0, out
    lines = [line for line in out.splitlines() if line.strip()]

    source_lines = [line for line in lines if not line.startswith("removed ")][:-1]
    reported = {}
    for line in source_lines:
        parts = line.split(" ", 2)
        assert len(parts) == 3, line
        status, _kind, sid = parts
        reported[sid] = status

    assert sorted(reported) == source_ids, out
    for sid in source_ids:
        assert reported[sid] == "unchanged", out

    assert not any(line.startswith("removed ") for line in lines), out
    assert lines[-1] == "0 new, 0 changed, " + str(len(source_ids)) + " unchanged, 0 removed", out