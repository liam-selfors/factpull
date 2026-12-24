# hotdocs-criterion: sha256:0ae4ce744a7390de5b64127331eff65aec7a26e6a7143621210b65e3fb86d61b
import hashlib
import json
from pathlib import Path

import scan_task


def tool_root():
    gen = next(p for p in Path(scan_task.__file__).resolve().parents if p.name == "gen")
    return str(gen.parent)


def make_workspace(tmp_path):
    ws = tmp_path / "ws"
    ws.mkdir()
    (ws / "factpull.toml").write_text('[sources]\npaths = ["sources"]\n', encoding="utf-8")
    src = ws / "sources"
    src.mkdir()
    files = {
        "customers.csv": "customer_id,name\n1,Ada\n2,Bob\n",
        "orders.json": '[{"order_id": 1, "customer_id": 1}]\n',
        "app.log": "2001-03-30 09:14:02,120 INFO deal D-101 approved\n",
        "memo.md": "# Memo\n\nAcme Corp hired Jane Doe as CFO.\n",
    }
    for name, text in files.items():
        (src / name).write_text(text, encoding="utf-8")
    return ws, sorted("sources/" + name for name in files)


def write_built_state(ws, source_ids):
    # The state a build leaves: source id -> content hash (SHA-256 of bytes),
    # in the documented state file format.
    state = {}
    for sid in source_ids:
        data = (ws / sid).read_bytes()
        state[sid] = hashlib.sha256(data).hexdigest()
    state_path = ws / ".factpull" / "state.json"
    state_path.parent.mkdir(parents=True, exist_ok=True)
    state_path.write_bytes(
        (json.dumps(state, indent=2, sort_keys=True) + "\n").encode("utf-8")
    )


def test_scan_after_build_reports_every_source_unchanged(tmp_path, monkeypatch, capsys):
    ws, source_ids = make_workspace(tmp_path)
    write_built_state(ws, source_ids)
    monkeypatch.chdir(ws)

    rc = scan_task.main(["scan", "--workspace", str(ws)], repo_root=tool_root())
    out = capsys.readouterr().out

    assert rc == 0, out
    lines = [line for line in out.splitlines() if line.strip()]
    assert lines, out

    summary = lines[-1]
    source_lines = lines[:-1]

    assert not any(line.startswith("removed ") for line in source_lines), out
    assert len(source_lines) == len(source_ids), out

    seen = []
    for line in source_lines:
        parts = line.split(" ", 2)
        assert len(parts) == 3, line
        status, kind, sid = parts
        assert status == "unchanged", line
        seen.append(sid)
    assert seen == source_ids, out

    assert summary == "0 new, 0 changed, " + str(len(source_ids)) + " unchanged, 0 removed", out