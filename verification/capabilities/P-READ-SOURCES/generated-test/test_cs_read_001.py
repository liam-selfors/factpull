# hotdocs-criterion: sha256:f5921651e9a05f207912b35d963981092ef84ef3271cf9ed83a671a9b0c7df50
import os

import factpull_cli


EXPECTED = {
    "sources/customers.csv": "table",
    "sources/orders.json": "tree",
    "sources/app.log": "log",
    "sources/memo.md": "text",
}


def _make_workspace(root):
    ws = root / "ws"
    ws.mkdir()
    (ws / "factpull.toml").write_text("", encoding="utf-8")
    src = ws / "sources"
    src.mkdir()
    (src / "customers.csv").write_text(
        "customer_id,name,email\n1,Ada,ada@example.com\n2,Bob,bob@example.com\n",
        encoding="utf-8",
    )
    (src / "orders.json").write_text(
        '[{"order_id": 7, "customer_id": 1, "total": "12.50"}]\n',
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


def test_cs_read_001_scan_lists_each_source_with_its_kind(tmp_path, monkeypatch, capsys):
    ws = _make_workspace(tmp_path)
    monkeypatch.chdir(ws)

    code = factpull_cli.main(["scan"])
    captured = capsys.readouterr()

    assert code == 0, "stdout:\n" + captured.out + "\nstderr:\n" + captured.err

    lines = [line for line in captured.out.splitlines() if line.strip()]

    # Lines that name a source id as a token.
    source_lines = [
        line for line in lines
        if any(tok.startswith("sources/") for tok in line.split())
    ]
    assert len(source_lines) == len(EXPECTED), captured.out

    for source_id, kind in EXPECTED.items():
        matching = [line for line in lines if source_id in line.split()]
        assert len(matching) == 1, (source_id, captured.out)
        tokens = matching[0].split()
        assert kind in tokens, (source_id, kind, matching[0])
        other_kinds = {"table", "tree", "log", "text", "audio"} - {kind}
        assert not (other_kinds & set(tokens)), (source_id, matching[0])

    assert os.path.isfile(ws / "factpull.toml")