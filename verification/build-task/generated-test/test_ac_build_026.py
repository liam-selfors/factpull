# hotdocs-criterion: sha256:5f3384e7e209bc76bfdc80d8994d9191884d67982ea4f53aa947a65442441a71
import os
import stat
import sys

import build_task


VTT = "WEBVTT\n\n00:00:01.000 --> 00:00:02.000\n<v Ada>We ship Friday.\n"
CLAIMS = (
    "{not json\n"
    '{"claim_id": "x", "claim_key": "k", "matched": null, "observation_id": "zz", "rule": "new"}\n'
)


def make_fake_dmt(tmp_path, log_path):
    template = str(tmp_path / "template.duckdb")
    script = tmp_path / "fake_dmt.py"
    src = (
        "#!" + sys.executable + "\n"
        "import os, shutil, sys\n"
        "LOG = " + repr(str(log_path)) + "\n"
        "TEMPLATE = " + repr(template) + "\n"
        "arg = sys.argv[1] if len(sys.argv) > 1 else ''\n"
        "with open(LOG, 'a', encoding='utf-8') as f:\n"
        "    f.write(arg + '\\n')\n"
        "if arg == 'apply' and os.path.exists(TEMPLATE) and os.path.exists('profiles.yml'):\n"
        "    target = None\n"
        "    with open('profiles.yml', encoding='utf-8') as f:\n"
        "        for line in f:\n"
        "            s = line.strip()\n"
        "            if s.startswith('path:'):\n"
        "                target = s[len('path:'):].strip().strip(\"'\").strip('\"')\n"
        "    if target:\n"
        "        shutil.copyfile(TEMPLATE, target)\n"
        "if arg == 'plan':\n"
        "    os.makedirs('target', exist_ok=True)\n"
        "    with open(os.path.join('target', 'plan.json'), 'w', encoding='utf-8') as f:\n"
        "        f.write('{\"steps\": []}')\n"
        "if arg == 'test':\n"
        "    print('Tests: 1 passed, 0 failed, 0 errored')\n"
        "sys.exit(0)\n"
    )
    script.write_text(src, encoding="utf-8")
    script.chmod(script.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return str(script)


def test_ac_build_026_unreadable_claims_ledger_returns_3(tmp_path, monkeypatch, capsys):
    w = tmp_path / "w"
    w.mkdir()
    duckdb_path = str(tmp_path / "out.duckdb")
    toml = (
        "[sources]\n"
        "paths = [\"sources\"]\n"
        "\n"
        "[model]\n"
        "provider = \"none\"\n"
        "\n"
        "[output]\n"
        "duckdb_path = " + repr(duckdb_path) + "\n"
    )
    (w / "factpull.toml").write_text(toml, encoding="utf-8")
    (w / "sources").mkdir()
    (w / "sources" / "standup.vtt").write_text(VTT, encoding="utf-8")

    ledger = w / ".factpull" / "ledger"
    ledger.mkdir(parents=True)
    claims = ledger / "claims.jsonl"
    claims.write_bytes(CLAIMS.encode("utf-8"))
    before = claims.read_bytes()

    log_path = tmp_path / "dmt.log"
    dmt = make_fake_dmt(tmp_path, log_path)
    monkeypatch.setenv("FACTPULL_DMT", dmt)
    monkeypatch.chdir(tmp_path)

    code = build_task.main(["build", "--workspace", str(w)], repo_root=str(tmp_path))
    out, err = capsys.readouterr()

    assert code == 3, (out, err)
    assert err.startswith("factpull: cannot read "), err
    assert "claims.jsonl line 1: not a claim record" in err, err
    assert (not log_path.exists()) or log_path.read_text(encoding="utf-8") == "", (
        log_path.read_text(encoding="utf-8")
    )
    assert claims.read_bytes() == before