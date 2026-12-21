# hotdocs-criterion: sha256:172b2fe3e41de2fe1a440600929497bc1a9a752bb3fe6489830123a64e1ee255
"""CS-READ-001: "factpull scan" names each source's id and kind."""

import factpull_cli


EXPECTED = [
    ("sources/customers.csv", "table"),
    ("sources/orders.json", "tree"),
    ("sources/app.log", "log"),
    ("sources/memo.md", "text"),
]


def make_workspace(tmp_path):
    ws = tmp_path / "acme"
    ws.mkdir()
    (ws / "factpull.toml").write_text("", encoding="utf-8")
    src = ws / "sources"
    src.mkdir()
    (src / "customers.csv").write_text(
        "customer_id,name,email\n1,Ada,ada@example.com\n2,Bob,bob@example.com\n",
        encoding="utf-8",
    )
    (src / "orders.json").write_text(
        '{"orders": [{"order_id": 7, "customer_id": 1, "total": "19.99"}]}\n',
        encoding="utf-8",
    )
    (src / "app.log").write_text(
        "2001-03-30 09:14:02 INFO deal D-101 approved\n"
        "2001-03-30 09:15:10 WARN deal D-102 pending\n",
        encoding="utf-8",
    )
    (src / "memo.md").write_text(
        "# Memo\n\nAcme Corp hired Jane Doe as CFO.\n",
        encoding="utf-8",
    )
    return ws


def test_scan_prints_one_line_per_source_with_id_and_kind(tmp_path, monkeypatch, capsys):
    ws = make_workspace(tmp_path)
    monkeypatch.chdir(ws)

    code = factpull_cli.main(["scan"])
    out = capsys.readouterr().out

    assert code == 0, out

    lines = [line for line in out.splitlines() if line.strip()]
    for source_id, kind in EXPECTED:
        matching = [line for line in lines if source_id in line.split()]
        assert len(matching) == 1, (
            "expected exactly one line naming " + repr(source_id) + ", got " + repr(matching)
            + " in output:\n" + out
        )
        tokens = matching[0].split()
        assert kind in tokens, (
            "line for " + repr(source_id) + " does not name kind " + repr(kind)
            + ": " + repr(matching[0])
        )
        # No other expected kind is named on this source's line.
        other_kinds = {k for _, k in EXPECTED if k != kind}
        assert not (other_kinds & set(tokens)), (
            "line for " + repr(source_id) + " names a wrong kind: " + repr(matching[0])
        )

    # One line per source: no source line for anything else among the expected ids
    source_lines = [
        line for line in lines
        if any(sid in line.split() for sid, _ in EXPECTED)
    ]
    assert len(source_lines) == len(EXPECTED), out