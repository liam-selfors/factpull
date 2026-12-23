# hotdocs-criterion: sha256:4069ca60a949559729eff2bcbd01dfb66796a1af67986cde3db47d59ac6279ff
"""AC-BUILD-026: an unreadable ledger stops the build with exit 3 before any dmt command."""

import json
import os
import stat
import sys

import build_task


def _write_fake_dmt(tmp_path, log_path):
    template = tmp_path / "template.duckdb"
    source = (
        "#!" + sys.executable + "\n"
        "import os\n"
        "import shutil\n"
        "import sys\n"
        "LOG = " + repr(str(log_path)) + "\n"
        "TEMPLATE = " + repr(str(template)) + "\n"
        "arg = sys.argv[1] if len(sys.argv) > 1 else ''\n"
        "with open(LOG, 'a', encoding='utf-8') as f:\n"
        "    f.write(arg + '\\n')\n"
        "if arg == 'apply' and os.path.exists(TEMPLATE):\n"
        "    target = None\n"
        "    if os.path.exists('profiles.yml'):\n"
        "        with open('profiles.yml', encoding='utf-8') as f:\n"
        "            for line in f:\n"
        "                s = line.strip()\n"
        "                if s.startswith('path:'):\n"
        "                    target = s[len('path:'):].strip().strip(\"'\").strip('\"')\n"
        "    if target:\n"
        "        shutil.copyfile(TEMPLATE, target)\n"
        "if arg == 'test':\n"
        "    print('Tests: 1 passed, 0 failed, 0 errored')\n"
        "sys.exit(0)\n"
    )
    dmt = tmp_path / "fake_dmt"
    dmt.write_text(source, encoding="utf-8")
    dmt.chmod(dmt.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return dmt


def test_ac_build_026_unreadable_ledger_returns_3_before_dmt(tmp_path, monkeypatch, capsys):
    w = tmp_path / "w"
    w.mkdir()
    duckdb_path = tmp_path / "out.duckdb"
    toml = (
        "[model]\n"
        "provider = \"none\"\n"
        "\n"
        "[output]\n"
        "duckdb_path = " + json.dumps(str(duckdb_path)) + "\n"
    )
    (w / "factpull.toml").write_text(toml, encoding="utf-8")

    sources = w / "sources"
    sources.mkdir()
    (sources / "standup.vtt").write_bytes(
        b"WEBVTT\n\n00:00:01.000 --> 00:00:02.000\n<v Ada>We ship Friday.\n"
    )

    ledger = w / ".factpull" / "ledger"
    ledger.mkdir(parents=True)
    claims = ledger / "claims.jsonl"
    claims_bytes = (
        b"{not json\n"
        b'{"claim_id": "x", "claim_key": "k", "matched": null, "observation_id": "zz", "rule": "new"}\n'
    )
    claims.write_bytes(claims_bytes)

    log_path = tmp_path / "dmt.log"
    dmt = _write_fake_dmt(tmp_path, log_path)
    monkeypatch.setenv("FACTPULL_DMT", str(dmt))

    rc = build_task.main(["build", "--workspace", str(w)])
    captured = capsys.readouterr()

    assert rc == 3, (rc, captured.out, captured.err)
    assert captured.err.startswith("factpull: cannot read "), captured.err
    assert "claims.jsonl line 1: not a claim record" in captured.err, captured.err

    ran = log_path.read_text(encoding="utf-8") if log_path.exists() else ""
    assert ran.strip() == "", ran

    assert claims.read_bytes() == claims_bytes