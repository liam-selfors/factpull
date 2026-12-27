# hotdocs-criterion: sha256:45b2d748a526a4cec786c0697aadbe7ab462893de1978fc7222ea0279155fac7
import os

import factpull_cli


SOURCES = [
    ("customers.csv", "table", "customer_id,name,email\n1,Ada,ada@example.com\n2,Bob,bob@example.com\n"),
    ("orders.json", "tree", '{"orders": [{"order_id": 1, "customer_id": 1, "total": "10.50"}]}\n'),
    ("app.log", "log", "2001-03-30 09:14:02,120 INFO deal D-101 approved\n2001-03-30 09:15:00,000 WARN slow response\n"),
    ("memo.md", "text", "# Memo\n\nAcme Corp hired Jane Doe as CFO.\n"),
]


def _make_workspace(tmp_path):
    ws = tmp_path / "acme"
    ws.mkdir()
    (ws / "factpull.toml").write_text("", encoding="utf-8")
    src = ws / "sources"
    src.mkdir()
    for name, _kind, content in SOURCES:
        (src / name).write_text(content, encoding="utf-8")
    return ws


def test_cs_read_001_scan_lists_each_source_with_its_kind(tmp_path, monkeypatch, capsys):
    ws = _make_workspace(tmp_path)
    monkeypatch.chdir(str(ws))

    code = factpull_cli.main(["scan"])
    captured = capsys.readouterr()

    assert code == 0, "exit code " + repr(code) + "; stderr: " + repr(captured.err)

    lines = [line for line in captured.out.splitlines() if line.strip()]
    for name, kind, _content in SOURCES:
        source_id = "sources/" + name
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
            "line for " + repr(source_id) + " names a wrong kind: " + repr(matching[0])
        )