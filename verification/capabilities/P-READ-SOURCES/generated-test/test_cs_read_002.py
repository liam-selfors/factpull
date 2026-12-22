# hotdocs-criterion: sha256:f6f19d25faf0236d56555589b32ae2f425ed5b024664d710fe911d5443c5bf86
import hashlib
import json
import os

import factpull_cli


SOURCES = {
    "customers.csv": (b"customer_id,name,email\n1,Ada,ada@example.com\n2,Bob,bob@example.com\n", "table"),
    "orders.json": (b'{"orders": [{"order_id": 1, "customer_id": 1, "total": "9.50"}]}\n', "tree"),
    "app.log": (b"2025-03-01 09:00:00 INFO deal D-101 approved\n2025-03-01 09:05:00 WARN slow response\n", "log"),
    "memo.md": (b"# Memo\n\nAcme Corp hired Jane Doe as CFO.\n", "text"),
}


def _make_built_workspace(tmp_path):
    ws = tmp_path / "ws"
    src = ws / "sources"
    src.mkdir(parents=True)
    (ws / "factpull.toml").write_text("", encoding="utf-8")
    state = {}
    for name, (data, _kind) in SOURCES.items():
        (src / name).write_bytes(data)
        state["sources/" + name] = hashlib.sha256(data).hexdigest()
    state_dir = ws / ".factpull"
    state_dir.mkdir()
    text = json.dumps(state, indent=2, sort_keys=True) + "\n"
    (state_dir / "state.json").write_bytes(text.encode("utf-8"))
    return ws


def test_cs_read_002_rescan_of_unchanged_built_workspace_reports_all_unchanged(tmp_path, capsys):
    ws = _make_built_workspace(tmp_path)
    capsys.readouterr()

    rc = factpull_cli.main(["scan", "--workspace", str(ws)])
    out = capsys.readouterr().out

    assert rc == 0
    lines = [line for line in out.splitlines() if line.strip()]

    expected_ids = sorted("sources/" + name for name in SOURCES)
    source_lines = lines[:-1]
    assert len(source_lines) == len(expected_ids), out

    seen_ids = []
    for line in source_lines:
        parts = line.split()
        assert len(parts) == 3, line
        status, kind, source_id = parts
        assert status == "unchanged", line
        assert source_id in expected_ids, line
        assert kind == SOURCES[source_id[len("sources/"):]][1], line
        seen_ids.append(source_id)
    assert seen_ids == expected_ids

    assert not any(line.startswith("removed ") for line in lines)
    assert lines[-1] == "0 new, 0 changed, " + str(len(SOURCES)) + " unchanged, 0 removed"

    # Sources are untouched by the scan.
    for name, (data, _kind) in SOURCES.items():
        assert (ws / "sources" / name).read_bytes() == data
    assert os.path.isfile(ws / ".factpull" / "state.json")