# hotdocs-criterion: sha256:b6cddd919d64ed87353574e50ee8ff8179e0ba4080b7e1cb631b766a448a06ac
import hashlib
import json
import os
from pathlib import Path

import scan_task


def tool_root():
    gen = next(p for p in Path(scan_task.__file__).resolve().parents if p.name == "gen")
    return str(gen.parent)


SOURCES = {
    "customers.csv": ("table", b"customer_id,name\n1,Ada\n2,Bob\n"),
    "orders.json": ("tree", b'[{"order_id": 1, "customer_id": 1}]\n'),
    "app.log": ("log", b"2025-01-01 10:00:00 INFO started\n2025-01-01 10:00:01 INFO ready\n"),
    "memo.md": ("text", b"# Memo\n\nAcme Corp hired Jane Doe as CFO.\n"),
}


def make_built_workspace(tmp_path):
    ws = tmp_path / "ws"
    ws.mkdir()
    (ws / "factpull.toml").write_text("", encoding="utf-8")
    src = ws / "sources"
    src.mkdir()
    state = {}
    for name, (_kind, data) in SOURCES.items():
        (src / name).write_bytes(data)
        state["sources/" + name] = hashlib.sha256(data).hexdigest()
    # The state a previous build leaves behind, as the state file format gives it.
    state_dir = ws / ".factpull"
    state_dir.mkdir()
    text = json.dumps(state, indent=2, sort_keys=True) + "\n"
    (state_dir / "state.json").write_bytes(text.encode("utf-8"))
    return ws


def run_scan(ws, capsys):
    capsys.readouterr()
    code = scan_task.main(["scan", "--workspace", str(ws)], repo_root=tool_root())
    out = capsys.readouterr().out
    return code, out


def test_rescan_of_unchanged_built_workspace_reports_every_source_unchanged(tmp_path, capsys, monkeypatch):
    ws = make_built_workspace(tmp_path)
    monkeypatch.chdir(ws)

    for _ in range(2):
        code, out = run_scan(ws, capsys)
        assert code == 0, out
        lines = [line.strip() for line in out.splitlines() if line.strip()]

        for name, (kind, _data) in SOURCES.items():
            sid = "sources/" + name
            assert "unchanged " + kind + " " + sid in lines, out

        source_lines = [l for l in lines if l.endswith(tuple("sources/" + n for n in SOURCES))]
        assert len(source_lines) == len(SOURCES), out
        for line in source_lines:
            assert line.split()[0] == "unchanged", out

        for line in lines:
            first = line.split()[0]
            assert first not in ("new", "changed", "removed"), out

        assert "0 new, 0 changed, " + str(len(SOURCES)) + " unchanged, 0 removed" in lines, out