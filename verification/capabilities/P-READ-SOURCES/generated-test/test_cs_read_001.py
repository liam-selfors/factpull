# hotdocs-criterion: sha256:bf66cddd3b7d00ff021e72281ffbdb75067ab09b40b86a0bfa7906eefb27d9c4
"""CS-READ-001: "factpull scan" names each source's id and kind.

Given a workspace whose sources folder holds customers.csv, orders.json,
app.log and memo.md, when "factpull scan" runs in that workspace, then it
exits 0 and prints one line per source naming its source id and its kind:
table, tree, log and text respectively.
"""

import factpull_cli


EXPECTED = {
    "sources/customers.csv": "table",
    "sources/orders.json": "tree",
    "sources/app.log": "log",
    "sources/memo.md": "text",
}


def _make_workspace(root):
    (root / "factpull.toml").write_text("", encoding="utf-8")
    sources = root / "sources"
    sources.mkdir()
    (sources / "customers.csv").write_text(
        "customer_id,name,email\n1,Ada,ada@example.com\n2,Bob,bob@example.com\n",
        encoding="utf-8",
    )
    (sources / "orders.json").write_text(
        '{"orders": [{"id": 1, "customer_id": 1, "total": "10.50"},'
        ' {"id": 2, "customer_id": 2, "total": "7.25"}]}\n',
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


def test_scan_prints_source_id_and_kind_per_source(tmp_path, monkeypatch, capsys):
    workspace = tmp_path / "acme"
    workspace.mkdir()
    _make_workspace(workspace)
    monkeypatch.chdir(workspace)

    code = factpull_cli.main(["scan"])
    captured = capsys.readouterr()

    assert code == 0, "stdout:\n" + captured.out + "\nstderr:\n" + captured.err

    lines = [line for line in captured.out.splitlines() if line.strip()]
    for source_id, kind in EXPECTED.items():
        matching = [line for line in lines if source_id in line.split()]
        assert len(matching) == 1, (
            "expected exactly one line naming " + repr(source_id)
            + ", got " + repr(matching) + " in output:\n" + captured.out
        )
        tokens = matching[0].split()
        assert kind in tokens, (
            "line for " + repr(source_id) + " should name kind " + repr(kind)
            + ": " + repr(matching[0])
        )
        other_kinds = {"table", "tree", "log", "text", "audio"} - {kind}
        assert not (other_kinds & set(tokens)), (
            "line for " + repr(source_id) + " names a wrong kind: "
            + repr(matching[0])
        )

    source_lines = [
        line for line in lines
        if any(sid in line.split() for sid in EXPECTED)
    ]
    assert len(source_lines) == len(EXPECTED)