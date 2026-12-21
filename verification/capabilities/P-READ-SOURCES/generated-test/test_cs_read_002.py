# hotdocs-criterion: sha256:df36c3710985d9d7d912f9781b3bcb66cd442ae8b85439eea69e3afa3984d4c2
import hashlib
import json
import os

import scan_task


SOURCES = {
    "customers.csv": ("table", b"customer_id,name,email\n1,Ada,ada@example.com\n2,Bob,bob@example.com\n"),
    "orders.json": ("tree", b'{"orders": [{"order_id": 7, "customer_id": 1, "total": "12.50"}]}\n'),
    "app.log": ("log", b"2001-03-30 09:14:02 INFO deal D-101 approved\n2001-03-30 09:15:10 WARN slow response\n"),
    "memo.md": ("text", b"# Memo\n\nAcme Corp hired Jane Doe as CFO.\n"),
}


def _make_built_workspace(tmp_path):
    ws = tmp_path / "ws"
    ws.mkdir()
    (ws / "factpull.toml").write_text("", encoding="utf-8")
    src = ws / "sources"
    src.mkdir()
    state = {}
    for name, (_kind, data) in SOURCES.items():
        (src / name).write_bytes(data)
        state["sources/" + name] = hashlib.sha256(data).hexdigest()
    run_dir = ws / ".factpull"
    run_dir.mkdir()
    (run_dir / "state.json").write_bytes(
        (json.dumps(state, indent=2, sort_keys=True) + "\n").encode("utf-8")
    )
    return ws


def _run_scan(ws, repo_root, capsys):
    rc = scan_task.main(["scan", "--workspace", str(ws)], repo_root=repo_root)
    out = capsys.readouterr().out
    return rc, out


def test_rescan_of_built_unchanged_workspace_reports_every_source_unchanged(tmp_path, capsys):
    ws = _make_built_workspace(tmp_path)
    # A repo_root without gen/ so dependencies come from the tool's own copies.
    repo_root = tmp_path / "repo"
    repo_root.mkdir()

    rc, out = _run_scan(ws, str(repo_root), capsys)
    assert rc == 0, out

    lines = [ln for ln in out.splitlines() if ln.strip()]
    source_lines = [ln for ln in lines if len(ln.split()) == 3 and ln.split()[0] in ("new", "changed", "unchanged")]

    expected_ids = sorted("sources/" + name for name in SOURCES)
    seen = {}
    for ln in source_lines:
        status, kind, sid = ln.split()
        seen[sid] = (status, kind)

    assert sorted(seen) == expected_ids, out
    for name, (kind, _data) in SOURCES.items():
        sid = "sources/" + name
        assert seen[sid] == ("unchanged", kind), out

    assert not any(ln.startswith("removed ") for ln in lines), out
    assert "0 new, 0 changed, 4 unchanged, 0 removed" in lines, out

    # Running again still reports everything unchanged.
    rc2, out2 = _run_scan(ws, str(repo_root), capsys)
    assert rc2 == 0, out2
    assert "0 new, 0 changed, 4 unchanged, 0 removed" in out2.splitlines(), out2
    for name, (kind, _data) in SOURCES.items():
        assert "unchanged " + kind + " sources/" + name in out2.splitlines(), out2