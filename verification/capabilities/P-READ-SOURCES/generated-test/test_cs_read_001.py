# hotdocs-criterion: sha256:a5acedb80c5f9ab72e61da6f77f29214daabbe25e517bc1fc7bda2fe4e33994e
"""CS-READ-001: "factpull scan" lists each source with its source id and kind."""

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
    # An empty factpull.toml: every key at its default (sources.paths = ["sources"]).
    (ws / "factpull.toml").write_text("", encoding="utf-8")
    sources = ws / "sources"
    sources.mkdir()
    (sources / "customers.csv").write_text(
        "customer_id,name,email\n"
        "1,Ada,ada@example.com\n"
        "2,Bob,bob@example.com\n",
        encoding="utf-8",
    )
    (sources / "orders.json").write_text(
        '{"orders": [{"order_id": 7, "customer_id": 1, "total": "12.50"},'
        ' {"order_id": 8, "customer_id": 2, "total": "3.00"}]}\n',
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


def test_scan_prints_one_line_per_source_with_id_and_kind(tmp_path, monkeypatch, capsys):
    ws = _make_workspace(tmp_path)
    monkeypatch.chdir(ws)

    code = factpull_cli.main(["scan"])
    out = capsys.readouterr().out

    assert code == 0, out

    lines = [line for line in out.splitlines() if line.strip()]

    for source_id, kind in EXPECTED.items():
        matching = [line for line in lines if source_id in line.split()]
        assert len(matching) == 1, (
            "expected exactly one line naming " + repr(source_id) + ", got " + repr(matching)
            + " in output " + repr(out)
        )
        tokens = matching[0].split()
        assert kind in tokens, (
            "line for " + repr(source_id) + " should name kind " + repr(kind)
            + ": " + repr(matching[0])
        )
        other_kinds = {"table", "tree", "log", "text", "audio"} - {kind}
        assert not (other_kinds & set(tokens)), (
            "line for " + repr(source_id) + " names another kind: " + repr(matching[0])
        )

    # Exactly one line per source: no other line names a file under sources/.
    source_lines = [
        line for line in lines
        if any(tok.startswith("sources/") for tok in line.split())
    ]
    assert len(source_lines) == len(EXPECTED), repr(out)