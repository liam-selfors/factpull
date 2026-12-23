# hotdocs-criterion: sha256:f385b3a6cbf587d16f4e453abfb2262611f52d9cf2e1637642073c3094faa362
"""CS-READ-001: "factpull scan" lists each source with its id and kind."""

import factpull_cli


EXPECTED = {
    "sources/customers.csv": "table",
    "sources/orders.json": "tree",
    "sources/app.log": "log",
    "sources/memo.md": "text",
}


def _make_workspace(root):
    ws = root / "acme"
    ws.mkdir()
    (ws / "factpull.toml").write_text("", encoding="utf-8")
    sources = ws / "sources"
    sources.mkdir()
    (sources / "customers.csv").write_text(
        "customer_id,name,email\n1,Ada,ada@example.com\n2,Bob,bob@example.com\n",
        encoding="utf-8",
    )
    (sources / "orders.json").write_text(
        '{"orders": [{"order_id": 1, "customer_id": 1, "total": "9.50"}]}\n',
        encoding="utf-8",
    )
    (sources / "app.log").write_text(
        "2001-03-30 09:14:02,120 INFO deal D-101 approved\n"
        "2001-03-30 09:15:10,004 WARN deal D-102 pending review\n",
        encoding="utf-8",
    )
    (sources / "memo.md").write_text(
        "# Memo\n\nAcme Corp hired Jane Doe as CFO.\n",
        encoding="utf-8",
    )
    return ws


def test_cs_read_001_scan_prints_source_id_and_kind(tmp_path, monkeypatch, capsys):
    ws = _make_workspace(tmp_path)
    monkeypatch.chdir(ws)

    code = factpull_cli.main(["scan"])
    captured = capsys.readouterr()

    assert code == 0, "stdout:\n" + captured.out + "\nstderr:\n" + captured.err

    lines = [line for line in captured.out.splitlines() if line.strip()]
    for source_id, kind in EXPECTED.items():
        naming = [line for line in lines if source_id in line.split()]
        assert len(naming) == 1, (
            "expected exactly one line naming " + repr(source_id)
            + ", got " + repr(naming) + " in output:\n" + captured.out
        )
        tokens = naming[0].split()
        assert kind in tokens, (
            "line for " + repr(source_id) + " should name kind " + repr(kind)
            + ": " + repr(naming[0])
        )
        other_kinds = {"table", "tree", "log", "text", "audio"} - {kind}
        assert not (other_kinds & set(tokens)), (
            "line for " + repr(source_id) + " names a wrong kind: " + repr(naming[0])
        )