# hotdocs-criterion: sha256:dc56f042dc6f7ba081ef5ebc59457f3780595e0a4d8b99fba9729a7aefeb79ce
import factpull_cli


def _run(argv):
    try:
        code = factpull_cli.main(argv)
    except SystemExit as exc:
        code = exc.code
    if code is None:
        code = 0
    return code


def test_cs_read_001_scan_names_each_source_and_its_kind(tmp_path, monkeypatch, capsys):
    ws = tmp_path / "acme"
    ws.mkdir()
    (ws / "factpull.toml").write_text("", encoding="utf-8")
    sources = ws / "sources"
    sources.mkdir()
    (sources / "customers.csv").write_text(
        "customer_id,name,email\n1,Ada,ada@example.com\n2,Bob,bob@example.com\n",
        encoding="utf-8",
    )
    (sources / "orders.json").write_text(
        '{"orders": [{"order_id": 1, "customer_id": 1, "total": "9.50"},'
        ' {"order_id": 2, "customer_id": 2, "total": "12.00"}]}\n',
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

    monkeypatch.chdir(ws)
    capsys.readouterr()
    code = _run(["scan"])
    captured = capsys.readouterr()

    assert code == 0, "exit code " + repr(code) + "; stderr: " + repr(captured.err)

    lines = [line for line in captured.out.splitlines() if line.strip()]
    expected = [
        ("sources/customers.csv", "table"),
        ("sources/orders.json", "tree"),
        ("sources/app.log", "log"),
        ("sources/memo.md", "text"),
    ]
    for source_id, kind in expected:
        matching = [line for line in lines if source_id in line.split()]
        assert len(matching) == 1, (
            "expected exactly one line naming " + repr(source_id) + ", got " + repr(matching)
            + " in output " + repr(captured.out)
        )
        tokens = matching[0].split()
        assert kind in tokens, (
            "line for " + repr(source_id) + " does not name kind " + repr(kind) + ": " + repr(matching[0])
        )
        other_kinds = {"table", "tree", "log", "text", "audio"} - {kind}
        assert not (other_kinds & set(tokens)), (
            "line for " + repr(source_id) + " names another kind: " + repr(matching[0])
        )

    source_lines = [
        line for line in lines
        if any(source_id in line.split() for source_id, _ in expected)
    ]
    assert len(source_lines) == 4, repr(captured.out)