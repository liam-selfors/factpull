# hotdocs-criterion: sha256:8b371406dd5048a3a53b5a55636388b3506e7b2adbb79e1ffb65566ad5dfbe40
import os
import stat
import sys

import build_task


def _write_fake_dmt(tmp_path, log_path):
    template = str(tmp_path / "template.duckdb")
    lines = [
        "#!" + sys.executable,
        "import os",
        "import shutil",
        "import sys",
        "LOG = " + repr(str(log_path)),
        "TEMPLATE = " + repr(template),
        "arg = sys.argv[1] if len(sys.argv) > 1 else ''",
        "with open(LOG, 'a', encoding='utf-8') as f:",
        "    f.write(arg + '\\n')",
        "if arg == 'apply' and os.path.exists(TEMPLATE):",
        "    target = None",
        "    if os.path.exists('profiles.yml'):",
        "        with open('profiles.yml', encoding='utf-8') as f:",
        "            for line in f:",
        "                s = line.strip()",
        "                if s.startswith('path:'):",
        "                    target = s[len('path:'):].strip().strip(\"'\").strip('\"')",
        "                    break",
        "    if target:",
        "        shutil.copyfile(TEMPLATE, target)",
        "if arg == 'plan':",
        "    os.makedirs('target', exist_ok=True)",
        "    with open(os.path.join('target', 'plan.json'), 'w', encoding='utf-8') as f:",
        "        f.write('{\"steps\": []}')",
        "if arg == 'test':",
        "    print('Tests: 1 passed, 0 failed, 0 errored')",
        "sys.exit(0)",
    ]
    script = tmp_path / "fake_dmt.py"
    script.write_text("\n".join(lines) + "\n", encoding="utf-8")
    script.chmod(script.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return script


def test_ac_build_026_unreadable_claims_ledger_returns_3(tmp_path, monkeypatch, capsys):
    w = tmp_path / "w"
    (w / "sources").mkdir(parents=True)
    duckdb_path = str(tmp_path / "out.duckdb")
    toml = (
        "[sources]\n"
        "paths = [\"sources\"]\n"
        "\n"
        "[model]\n"
        "provider = \"none\"\n"
        "\n"
        "[output]\n"
        "duckdb_path = " + repr(duckdb_path).replace("'", '"') + "\n"
    )
    # repr of a path may contain backslashes on Windows; use a literal string there.
    toml = (
        "[sources]\n"
        "paths = [\"sources\"]\n"
        "\n"
        "[model]\n"
        "provider = \"none\"\n"
        "\n"
        "[output]\n"
        "duckdb_path = '" + duckdb_path + "'\n"
    )
    (w / "factpull.toml").write_text(toml, encoding="utf-8")
    (w / "sources" / "standup.vtt").write_text(
        "WEBVTT\n\n00:00:01.000 --> 00:00:02.000\n<v Ada>We ship Friday.\n",
        encoding="utf-8",
    )

    ledger = w / ".factpull" / "ledger"
    ledger.mkdir(parents=True)
    claims = ledger / "claims.jsonl"
    content = (
        b"{not json\n"
        b'{"claim_id": "x", "claim_key": "k", "matched": null, "observation_id": "zz", "rule": "new"}\n'
    )
    claims.write_bytes(content)

    log_path = tmp_path / "dmt.log"
    script = _write_fake_dmt(tmp_path, log_path)
    monkeypatch.setenv("FACTPULL_DMT", str(script))

    rc = build_task.main(["build", "--workspace", str(w)])
    captured = capsys.readouterr()

    assert rc == 3, captured.err
    assert captured.err.startswith("factpull: cannot read "), captured.err
    assert "claims.jsonl line 1: not a claim record" in captured.err, captured.err

    ran = log_path.read_text(encoding="utf-8") if log_path.exists() else ""
    assert ran == "", "fake dmt was run: " + repr(ran)

    assert claims.read_bytes() == content