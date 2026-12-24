# hotdocs-criterion: sha256:4432fddb72ac9ca5095d2f658bac79c1a97207fc424b661cfb5a0dfe7fa68cd9
"""CS-READ-001: factpull scan lists each source with its id and kind."""

import factpull_cli


def _write_workspace(root):
    (root / "factpull.toml").write_text("", encoding="utf-8")
    sources = root / "sources"
    sources.mkdir()
    (sources / "customers.csv").write_text(
        "customer_id,name,email\n1,Ada,ada@example.com\n2,Bob,bob@example.com\n",
        encoding="utf-8",
    )
    (sources / "orders.json").write_text(
        '{"orders": [{"order_id": 7, "customer_id": 1, "total": "12.50"}]}\n',
        encoding="utf-8",
    )
    (sources / "app.log").write_text(
        "2001-03-30 09:14:02,120 INFO deal D-101 approved\n"
        "2001-03-30 09:15:10,004 WARN deal D-102 pending\n",
        encoding="utf-8",
    )
    (sources / "memo.md").write_text(
        "# Memo\n\nAcme Corp hired Jane Doe as CFO.\n",
        encoding="utf-8",
    )


def test_cs_read_001_scan_prints_source_id_and_kind(tmp_path, monkeypatch, capsys):
    workspace = tmp_path / "ws"
    workspace.mkdir()
    _write_workspace(workspace)
    monkeypatch.chdir(workspace)

    code = factpull_cli.main(["scan"])
    out = capsys.readouterr().out

    assert code == 0, out

    expected = {
        "sources/customers.csv": "table",
        "sources/orders.json": "tree",
        "sources/app.log": "log",
        "sources/memo.md": "text",
    }

    lines = [line for line in out.splitlines() if line.strip()]
    for source_id, kind in expected.items():
        matching = [
            line for line in lines
            if len(line.split()) == 3 and line.split()[2] == source_id
        ]
        assert len(matching) == 1, (source_id, out)
        status, got_kind, got_id = matching[0].split()
        assert status in ("new", "changed", "unchanged"), matching[0]
        assert got_kind == kind, matching[0]
        assert got_id == source_id

    source_lines = [
        line for line in lines
        if len(line.split()) == 3
        and line.split()[0] in ("new", "changed", "unchanged")
    ]
    assert len(source_lines) == len(expected), out