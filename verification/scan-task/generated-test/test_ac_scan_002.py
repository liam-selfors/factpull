# hotdocs-criterion: sha256:4eedc05fb9a989ce05a2637ce81663961c34ac53b209ee289db4d5839d0ef522
import hashlib
import json
import os
from pathlib import Path

import scan_task


def _tool_root():
    gen = next(p for p in Path(scan_task.__file__).resolve().parents if p.name == "gen")
    return str(gen.parent)


def test_ac_scan_002_scan_prints_status_removed_and_summary_lines(tmp_path, capsys):
    repo_root = _tool_root()
    w = str(tmp_path / "w")

    rc_init = scan_task.main(["init", w], repo_root=repo_root)
    assert rc_init == 0
    capsys.readouterr()

    sources = Path(w) / "sources"
    sources.mkdir(parents=True, exist_ok=True)

    (sources / "customers.csv").write_bytes(b"id,name\n1,Acme\n2,Globex\n")
    (sources / "orders.json").write_bytes(b'[{"id": 1, "customer": 1}]\n')
    app_log_bytes = b"2026-01-01 INFO started\n2026-01-01 INFO stopped\n"
    (sources / "app.log").write_bytes(app_log_bytes)
    (sources / "memo.md").write_bytes(b"# Memo\n\nAcme is a customer.\n")

    state = {
        "sources/app.log": hashlib.sha256(app_log_bytes).hexdigest(),
        "sources/memo.md": "0" * 64,
        "sources/gone.csv": "1" * 64,
    }
    state_dir = Path(w) / ".factpull"
    state_dir.mkdir(parents=True, exist_ok=True)
    (state_dir / "state.json").write_bytes(
        (json.dumps(state, indent=2, sort_keys=True) + "\n").encode("utf-8")
    )

    rc = scan_task.main(["scan", "--workspace", w], repo_root=repo_root)
    captured = capsys.readouterr()

    assert rc == 0
    assert captured.out.splitlines() == [
        "unchanged log sources/app.log",
        "new table sources/customers.csv",
        "changed text sources/memo.md",
        "new tree sources/orders.json",
        "removed - sources/gone.csv",
        "2 new, 1 changed, 1 unchanged, 1 removed",
    ]