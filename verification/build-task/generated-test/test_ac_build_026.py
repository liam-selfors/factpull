# hotdocs-criterion: sha256:6eacf0c840c8742ab630473ebc8f393a56775593eca9dde3cfada099027140f0
import json
import os
import stat
import sys

import build_task


def _write_fake_dmt(tmp_path, log_path, template_path):
    script = tmp_path / "fake_dmt.py"
    lines = [
        "#!" + sys.executable,
        "import os",
        "import shutil",
        "import sys",
        "LOG = " + repr(str(log_path)),
        "TEMPLATE = " + repr(str(template_path)),
        "arg = sys.argv[1] if len(sys.argv) > 1 else ''",
        "with open(LOG, 'a', encoding='utf-8') as f:",
        "    f.write(arg + " + repr("\n") + ")",
        "if arg == 'apply' and os.path.exists(TEMPLATE):",
        "    target = None",
        "    if os.path.exists('profiles.yml'):",
        "        with open('profiles.yml', encoding='utf-8') as pf:",
        "            for line in pf:",
        "                s = line.strip()",
        "                if s.startswith('path:'):",
        "                    v = s[len('path:'):].strip()",
        "                    if len(v) >= 2 and v[0] == v[-1] and v[0] in " + repr("'\"") + ":",
        "                        v = v[1:-1]",
        "                    target = v",
        "                    break",
        "    if target:",
        "        shutil.copyfile(TEMPLATE, target)",
        "if arg == 'test':",
        "    print('Tests: 1 passed, 0 failed, 0 errored')",
        "sys.exit(0)",
        "",
    ]
    script.write_text("\n".join(lines), encoding="utf-8")
    script.chmod(script.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return script


def test_ac_build_026_unreadable_ledger_returns_3_before_dmt(tmp_path, monkeypatch, capsys):
    w = tmp_path / "w"
    w.mkdir()
    duckdb_path = tmp_path / "factpull.duckdb"
    toml_text = (
        "[sources]\n"
        "paths = [\"sources\"]\n"
        "\n"
        "[model]\n"
        "provider = \"none\"\n"
        "\n"
        "[output]\n"
        "duckdb_path = " + json.dumps(str(duckdb_path)) + "\n"
    )
    (w / "factpull.toml").write_text(toml_text, encoding="utf-8")

    sources = w / "sources"
    sources.mkdir()
    (sources / "standup.vtt").write_text(
        "WEBVTT\n\n00:00:01.000 --> 00:00:02.000\n<v Ada>We ship Friday.\n",
        encoding="utf-8",
    )

    ledger = w / ".factpull" / "ledger"
    ledger.mkdir(parents=True)
    claims = ledger / "claims.jsonl"
    claims_bytes = (
        "{not json\n"
        + '{"claim_id": "x", "claim_key": "k", "matched": null, "observation_id": "zz", "rule": "new"}\n'
    ).encode("utf-8")
    claims.write_bytes(claims_bytes)

    log_path = tmp_path / "dmt.log"
    template_path = tmp_path / "template.duckdb"
    script = _write_fake_dmt(tmp_path, log_path, template_path)
    monkeypatch.setenv("FACTPULL_DMT", str(script))

    rc = build_task.main(["build", "--workspace", str(w)], repo_root=str(tmp_path))
    captured = capsys.readouterr()

    assert rc == 3, (captured.out, captured.err)
    assert captured.err.startswith("factpull: cannot read "), captured.err
    assert "claims.jsonl line 1: not a claim record" in captured.err, captured.err

    ran = log_path.read_text(encoding="utf-8") if log_path.exists() else ""
    assert ran.strip() == "", ran

    assert claims.read_bytes() == claims_bytes