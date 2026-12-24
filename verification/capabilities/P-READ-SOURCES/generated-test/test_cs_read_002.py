# hotdocs-criterion: sha256:b5a3d9f39ff2e53967a985742f9ff384f6b484c5478aeebaf2bba7691f265bb2
import hashlib
import json
from pathlib import Path

import scan_task


def _tool_root():
    gen = next(p for p in Path(scan_task.__file__).resolve().parents if p.name == "gen")
    return str(gen.parent)


def _make_built_workspace(tmp_path):
    ws = tmp_path / "ws"
    ws.mkdir()
    (ws / "factpull.toml").write_text("", encoding="utf-8")
    src = ws / "sources"
    src.mkdir()
    files = {
        "customers.csv": b"customer_id,name\n1,Ada\n2,Bob\n",
        "orders.json": b'[{"order_id": 1, "customer_id": 1}]\n',
        "app.log": b"2001-03-30 09:14:02,120 INFO deal D-101 approved\n",
        "memo.md": b"# Memo\n\nAcme Corp hired Jane Doe as CFO.\n",
    }
    state = {}
    for name, data in files.items():
        (src / name).write_bytes(data)
        state["sources/" + name] = hashlib.sha256(data).hexdigest()
    # The state a completed build leaves behind, in the documented format.
    run_dir = ws / ".factpull"
    run_dir.mkdir()
    text = json.dumps(state, indent=2, sort_keys=True) + "\n"
    (run_dir / "state.json").write_bytes(text.encode("utf-8"))
    return ws, sorted(state)


def test_cs_read_002_rescan_reports_every_source_unchanged(tmp_path, capsys):
    ws, ids = _make_built_workspace(tmp_path)

    rc = scan_task.main(["scan", "--workspace", str(ws)], repo_root=_tool_root())
    out = capsys.readouterr().out

    assert rc == 0
    lines = [line for line in out.splitlines() if line.strip()]
    source_lines = lines[:-1]
    summary = lines[-1]

    assert len(source_lines) == len(ids), out
    seen = []
    for line in source_lines:
        parts = line.split(" ", 2)
        assert len(parts) == 3, line
        status, _kind, source_id = parts
        assert status == "unchanged", line
        seen.append(source_id)
    assert seen == ids

    assert not any(line.startswith("removed ") for line in lines)
    assert summary == "0 new, 0 changed, " + str(len(ids)) + " unchanged, 0 removed"