# hotdocs-criterion: sha256:2aaa54a9cae59a597f6046226df870d34eeadc1696a0d36169c298a76a1a35d2
"""CS-READ-001: "factpull scan" names each source's id and kind.

Given a workspace whose sources folder holds customers.csv, orders.json,
app.log and memo.md, when "factpull scan" runs in that workspace, it exits 0
and prints one line per source naming its source id and its kind: table,
tree, log and text respectively.
"""

import audio_reader
import chat_reader
import conv_records
import document_reader
import email_reader
import factpull_cli
import fp_config
import fp_records
import log_reader
import scan_task
import source_discovery
import table_ingest
import table_profiler
import tabular_reader
import transcript_reader
import tree_flattener
import tree_reader


EXPECTED = {
    "sources/customers.csv": "table",
    "sources/orders.json": "tree",
    "sources/app.log": "log",
    "sources/memo.md": "text",
}


def _make_workspace(root):
    root.mkdir(parents=True, exist_ok=True)
    # An empty factpull.toml takes every default: sources.paths = ["sources"].
    (root / "factpull.toml").write_text("", encoding="utf-8")
    sources = root / "sources"
    sources.mkdir()
    (sources / "customers.csv").write_text(
        "customer_id,name,email\n"
        "1,Ada,ada@example.com\n"
        "2,Bob,bob@example.com\n",
        encoding="utf-8",
    )
    (sources / "orders.json").write_text(
        '[{"order_id": 1, "customer_id": 1, "total": "9.50"},\n'
        ' {"order_id": 2, "customer_id": 2, "total": "12.00"}]\n',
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
    return root


def test_cs_read_001_scan_prints_id_and_kind_per_source(tmp_path, monkeypatch, capsys):
    workspace = _make_workspace(tmp_path / "acme")
    monkeypatch.chdir(workspace)

    code = factpull_cli.main(["scan"])

    captured = capsys.readouterr()
    assert code == 0, "factpull scan exited " + repr(code) + "; stderr: " + repr(captured.err)

    lines = [line for line in captured.out.splitlines() if line.strip()]

    for source_id, kind in EXPECTED.items():
        matching = [line for line in lines if source_id in line.split()]
        assert len(matching) == 1, (
            "expected exactly one line naming " + repr(source_id)
            + ", got " + repr(matching) + " in output " + repr(captured.out)
        )
        tokens = matching[0].split()
        assert kind in tokens, (
            "line for " + repr(source_id) + " does not name kind " + repr(kind)
            + ": " + repr(matching[0])
        )

    source_lines = [
        line for line in lines
        if any(tok.startswith("sources/") for tok in line.split())
    ]
    assert len(source_lines) == len(EXPECTED), (
        "expected one line per source, got " + repr(source_lines)
    )