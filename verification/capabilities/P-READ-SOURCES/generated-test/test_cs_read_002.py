# hotdocs-criterion: sha256:f293f41ed248b09d3c7533e568b39973e90827342f38533b98d830a7989c04af
"""CS-READ-002: a workspace built once, sources unchanged, scanned again:
every source is reported as unchanged."""

import hashlib
import json
import os

import scan_task


def _write_sources(sources_dir):
    files = {
        "customers.csv": b"customer_id,name,email\n1,Ada,ada@example.com\n2,Bob,bob@example.com\n",
        "orders.json": b'{"orders": [{"order_id": 7, "customer_id": 1, "total": "12.50"}]}\n',
        "app.log": (
            b"2001-03-30 09:14:02 INFO deal D-101 approved\n"
            b"2001-03-30 09:15:10 WARN deal D-102 pending review\n"
        ),
        "memo.md": b"# Memo\n\nAcme Corp hired Jane Doe as CFO.\n",
    }
    for name, data in files.items():
        with open(os.path.join(sources_dir, name), "wb") as fh:
            fh.write(data)
    return files


def _write_built_state(workspace, files):
    # The state a build leaves behind: one content hash per source id,
    # written exactly in the documented state file format.
    state = {}
    for name, data in files.items():
        state["sources/" + name] = hashlib.sha256(data).hexdigest()
    state_dir = os.path.join(workspace, ".factpull")
    os.makedirs(state_dir, exist_ok=True)
    text = json.dumps(state, indent=2, sort_keys=True) + "\n"
    with open(os.path.join(state_dir, "state.json"), "w", encoding="utf-8") as fh:
        fh.write(text)


def test_cs_read_002_unchanged_sources_reported_unchanged(tmp_path, capsys):
    workspace = tmp_path / "ws"
    workspace.mkdir()
    (workspace / "factpull.toml").write_text("", encoding="utf-8")
    sources_dir = workspace / "sources"
    sources_dir.mkdir()
    files = _write_sources(str(sources_dir))
    _write_built_state(str(workspace), files)

    # An empty repo_root so every dependency comes from the tool's own copy.
    repo_root = tmp_path / "repo"
    repo_root.mkdir()

    capsys.readouterr()
    code = scan_task.main(
        ["scan", "--workspace", str(workspace)], repo_root=str(repo_root)
    )
    out = capsys.readouterr().out

    assert code == 0, out
    lines = [line for line in out.splitlines() if line.strip()]

    expected_kinds = {
        "sources/app.log": "log",
        "sources/customers.csv": "table",
        "sources/memo.md": "text",
        "sources/orders.json": "tree",
    }

    source_lines = [
        line for line in lines
        if line.split(" ")[0] in ("new", "changed", "unchanged")
        and not line[0].isdigit()
    ]
    # One line per source, every one unchanged.
    assert len(source_lines) == len(expected_kinds), out
    for line in source_lines:
        assert line.split(" ")[0] == "unchanged", out

    for source_id, kind in sorted(expected_kinds.items()):
        assert "unchanged " + kind + " " + source_id in lines, out

    for line in lines:
        assert not line.startswith("new "), out
        assert not line.startswith("changed "), out
        assert not line.startswith("removed "), out

    assert lines[-1] == "0 new, 0 changed, 4 unchanged, 0 removed", out