# hotdocs-criterion: sha256:f146d00ca179110c6616010cf4ffa8d8e70d15e835731d4ec7ddd761876bbed3
import os
from pathlib import Path

import fp_config
import scan_task
import source_discovery


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _tool_root():
    gen = next(p for p in Path(scan_task.__file__).resolve().parents if p.name == "gen")
    return str(gen.parent)


def _make_workspace(tmp_path):
    ws = tmp_path / "ws"
    ws.mkdir()
    (ws / "factpull.toml").write_text(fp_config.default_config_text(), encoding="utf-8")
    src = ws / "sources"
    src.mkdir()
    (src / "customers.csv").write_text(
        "customer_id,name\n1,Ada\n2,Bob\n", encoding="utf-8"
    )
    (src / "orders.json").write_text(
        '[{"order_id": 1, "customer_id": 1}]\n', encoding="utf-8"
    )
    (src / "app.log").write_text(
        "2001-03-30 09:14:02,120 INFO deal D-101 approved\n", encoding="utf-8"
    )
    (src / "memo.md").write_text(
        "# Memo\n\nAcme Corp hired Jane Doe as CFO.\n", encoding="utf-8"
    )
    return ws


def _source_lines(out):
    lines = [l for l in out.splitlines() if l.strip()]
    return [l for l in lines if l.split(" ", 1)[0] in ("new", "changed", "unchanged")]


def test_cs_read_002_rescan_after_build_reports_every_source_unchanged(tmp_path, capsys, monkeypatch):
    tool_root = _tool_root()
    ws = _make_workspace(tmp_path)
    monkeypatch.chdir(str(ws))

    # First scan: everything is new.
    rc = scan_task.main(["scan", "--workspace", str(ws)], repo_root=tool_root)
    first = capsys.readouterr().out
    assert rc == 0
    first_lines = _source_lines(first)
    assert len(first_lines) == 4

    # Simulate the workspace having been built once: record the state a build saves.
    config = fp_config.load_config(str(ws))
    sources_cfg = field(config, "sources")
    sources = source_discovery.discover(
        field(sources_cfg, "paths"), field(sources_cfg, "exclude"), str(ws), repo_root=tool_root
    )
    assert len(sources) == 4
    state_path = os.path.join(str(ws), ".factpull", "state.json")
    source_discovery.save_state(sources, state_path)
    assert os.path.isfile(state_path)

    # Sources unchanged; scan again.
    rc = scan_task.main(["scan", "--workspace", str(ws)], repo_root=tool_root)
    out = capsys.readouterr().out
    assert rc == 0

    lines = _source_lines(out)
    expected_ids = sorted(
        ["sources/customers.csv", "sources/orders.json", "sources/app.log", "sources/memo.md"]
    )
    assert len(lines) == 4
    ids = []
    for line in lines:
        parts = line.split(" ")
        assert parts[0] == "unchanged", line
        ids.append(parts[-1])
    assert ids == expected_ids

    nonblank = [l for l in out.splitlines() if l.strip()]
    assert not any(l.startswith("removed ") for l in nonblank)
    assert nonblank[-1].strip() == "0 new, 0 changed, 4 unchanged, 0 removed"