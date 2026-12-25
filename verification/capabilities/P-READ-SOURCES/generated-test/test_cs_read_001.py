# hotdocs-criterion: sha256:fb33dff59d3cec438c88314684d7070a5e40b91170a61abadd75d73e5db91662
"""CS-READ-001: "factpull scan" lists each source with its source id and kind."""

import factpull_cli
import scan_task  # noqa: F401  (component modules importable as documented)
import source_discovery  # noqa: F401


SOURCES = {
    "customers.csv": "customer_id,name,email\n1,Ada,ada@example.com\n2,Bob,bob@example.com\n",
    "orders.json": '{"orders": [{"order_id": 1, "customer_id": 1, "total": "9.50"}]}\n',
    "app.log": (
        "2001-03-30 09:14:02,120 INFO deal D-101 approved\n"
        "2001-03-30 09:15:10,004 WARN deal D-102 pending\n"
    ),
    "memo.md": "# Memo\n\nAcme Corp hired Jane Doe as CFO.\n",
}

EXPECTED = [
    ("sources/customers.csv", "table"),
    ("sources/orders.json", "tree"),
    ("sources/app.log", "log"),
    ("sources/memo.md", "text"),
]


def _make_workspace(tmp_path):
    ws = tmp_path / "ws"
    ws.mkdir()
    (ws / "factpull.toml").write_text("", encoding="utf-8")
    src = ws / "sources"
    src.mkdir()
    for name, text in SOURCES.items():
        (src / name).write_text(text, encoding="utf-8")
    return ws


def test_cs_read_001_scan_lists_each_source_with_kind(tmp_path, monkeypatch, capsys):
    ws = _make_workspace(tmp_path)
    monkeypatch.chdir(ws)

    code = factpull_cli.main(["scan"])
    captured = capsys.readouterr()

    assert code == 0, "exit code " + repr(code) + "; stderr: " + repr(captured.err)

    lines = [line for line in captured.out.splitlines() if line.strip()]
    token_lines = [line.split() for line in lines]

    for source_id, kind in EXPECTED:
        matching = [toks for toks in token_lines if source_id in toks]
        assert len(matching) == 1, (
            "expected exactly one line naming " + repr(source_id)
            + ", got " + repr(matching) + " in output " + repr(captured.out)
        )
        assert kind in matching[0], (
            "line for " + repr(source_id) + " does not name kind "
            + repr(kind) + ": " + repr(matching[0])
        )

    # One line per source: no other source ids are listed.
    listed_ids = set()
    for toks in token_lines:
        for tok in toks:
            if tok.startswith("sources/"):
                listed_ids.add(tok)
    assert listed_ids == {sid for sid, _ in EXPECTED}, repr(listed_ids)