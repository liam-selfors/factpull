# hotdocs-criterion: sha256:d6154c75452dac4ee246d5d6fd05c7efc2e4202937891975cc963689ec362266
import os

import factpull_cli


def _write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)


def test_cs_read_001_scan_lists_each_source_with_its_kind(tmp_path, monkeypatch, capsys):
    ws = tmp_path / "acme"
    ws.mkdir()
    _write(ws / "factpull.toml", "")
    sources = ws / "sources"
    sources.mkdir()
    _write(sources / "customers.csv",
           "customer_id,name,email\n1,Ada,ada@example.com\n2,Bob,bob@example.com\n")
    _write(sources / "orders.json",
           '{"orders": [{"order_id": 7, "customer_id": 1, "total": "10.50"}]}\n')
    _write(sources / "app.log",
           "2001-03-30 09:14:02,120 INFO deal D-101 approved\n"
           "2001-03-30 09:15:00,000 WARN deal D-102 pending\n")
    _write(sources / "memo.md",
           "# Memo\n\nAcme Corp hired Jane Doe as CFO.\n")

    monkeypatch.chdir(ws)
    capsys.readouterr()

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
        matching = [line for line in lines if source_id in line.split()]
        assert len(matching) == 1, (source_id, out)
        tokens = matching[0].split()
        assert kind in tokens, (source_id, kind, matching[0])
        other_kinds = {"table", "tree", "log", "text", "audio"} - {kind}
        assert not (other_kinds & set(tokens)), (source_id, matching[0])