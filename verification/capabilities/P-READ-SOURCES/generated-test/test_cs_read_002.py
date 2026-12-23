# hotdocs-criterion: sha256:180f141e1c245ad125733fa5360fd6984a5c0d2292ece2c345391d5ddc052c4e
import hashlib
import json
import os

import fp_config
import scan_task


SOURCE_FILES = {
    "customers.csv": "customer_id,name,email\n1,Ada,ada@example.com\n2,Bob,bob@example.com\n",
    "orders.json": '{"orders": [{"order_id": 7, "customer_id": 1, "total": "12.50"}]}\n',
    "app.log": "2001-03-30 09:14:02,120 INFO deal D-101 approved\n"
               "2001-03-30 09:15:10,004 WARN deal D-102 pending\n",
    "memo.md": "# Memo\n\nAcme Corp hired Jane Doe as CFO.\n",
}


def _make_built_workspace(tmp_path):
    ws = tmp_path / "ws"
    ws.mkdir()
    (ws / "factpull.toml").write_text(fp_config.default_config_text(), encoding="utf-8")
    sources = ws / "sources"
    sources.mkdir()
    state = {}
    for name, text in SOURCE_FILES.items():
        data = text.encode("utf-8")
        (sources / name).write_bytes(data)
        state["sources/" + name] = hashlib.sha256(data).hexdigest()
    # The state a completed build leaves behind: one content hash per source.
    state_path = ws / ".factpull" / "state.json"
    state_path.parent.mkdir(parents=True, exist_ok=True)
    state_path.write_bytes(
        (json.dumps(state, indent=2, sort_keys=True) + "\n").encode("utf-8")
    )
    return ws, sorted(state)


def test_cs_read_002_unchanged_sources_reported_unchanged(tmp_path, capsys):
    ws, source_ids = _make_built_workspace(tmp_path)

    rc = scan_task.main(["scan", "--workspace", str(ws)])
    out = capsys.readouterr().out

    assert rc == 0, out
    lines = [line for line in out.splitlines() if line.strip()]

    status_lines = [
        line for line in lines
        if line.split(" ", 1)[0] in ("new", "changed", "unchanged")
    ]
    assert len(status_lines) == len(source_ids), out

    reported = {}
    for line in status_lines:
        parts = line.split(" ", 2)
        assert len(parts) == 3, line
        status, _kind, source_id = parts
        reported[source_id] = status

    assert sorted(reported) == source_ids, out
    for source_id in source_ids:
        assert reported[source_id] == "unchanged", out

    assert not any(line.startswith("removed -") for line in lines), out
    assert lines[-1] == "0 new, 0 changed, " + str(len(source_ids)) + " unchanged, 0 removed", out

    # Scanning does not alter the sources themselves.
    for name, text in SOURCE_FILES.items():
        assert (ws / "sources" / name).read_bytes() == text.encode("utf-8")
    assert os.path.isfile(os.path.join(str(ws), ".factpull", "state.json"))