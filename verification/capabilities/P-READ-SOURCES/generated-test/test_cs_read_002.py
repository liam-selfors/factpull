# hotdocs-criterion: sha256:7fd8649adf083480e27ec2e9a724f0103eb0af340b3464826a49ee21469de609
import hashlib
import json
import os
from pathlib import Path

import scan_task


SOURCES = {
    "customers.csv": b"customer_id,name,email\n1,Ada,ada@example.com\n2,Bob,bob@example.com\n",
    "orders.json": b'{"orders": [{"order_id": 1, "customer_id": 1, "total": "9.50"}]}\n',
    "app.log": b"2001-03-30 09:14:02,120 INFO deal D-101 approved\n"
               b"2001-03-30 09:15:00,000 WARN deal D-102 pending\n",
    "memo.md": b"# Memo\n\nAcme Corp hired Jane Doe as CFO.\n",
}

KINDS = {
    "customers.csv": "table",
    "orders.json": "tree",
    "app.log": "log",
    "memo.md": "text",
}


def tool_root():
    gen = next(p for p in Path(scan_task.__file__).resolve().parents if p.name == "gen")
    return str(gen.parent)


def make_built_workspace(tmp_path):
    ws = Path(os.path.realpath(str(tmp_path))) / "acme"
    ws.mkdir()
    (ws / "factpull.toml").write_text("", encoding="utf-8")
    src = ws / "sources"
    src.mkdir()
    state = {}
    for name, data in SOURCES.items():
        (src / name).write_bytes(data)
        state["sources/" + name] = hashlib.sha256(data).hexdigest()
    # The state a completed build leaves behind, in the documented format.
    state_path = ws / ".factpull" / "state.json"
    state_path.parent.mkdir(parents=True)
    state_path.write_bytes(
        (json.dumps(state, indent=2, sort_keys=True) + "\n").encode("utf-8")
    )
    return ws


def test_scan_after_build_reports_every_source_unchanged(tmp_path, capsys, monkeypatch):
    ws = make_built_workspace(tmp_path)
    monkeypatch.chdir(str(ws))

    code = scan_task.main(["scan", "--workspace", str(ws)], repo_root=tool_root())
    out = capsys.readouterr().out

    assert code == 0
    lines = [line.strip() for line in out.splitlines() if line.strip()]

    source_lines = [l for l in lines if l.split()[0] in ("new", "changed", "unchanged")]
    assert len(source_lines) == len(SOURCES)
    for name, kind in KINDS.items():
        expected = "unchanged " + kind + " sources/" + name
        assert expected in source_lines, (expected, out)

    for l in source_lines:
        assert l.split()[0] == "unchanged", out
    assert not any(l.startswith("removed ") for l in lines), out

    assert lines[-1] == "0 new, 0 changed, " + str(len(SOURCES)) + " unchanged, 0 removed", out