# hotdocs-criterion: sha256:0875785d86a3b61398d268598603381a27e3df41bb03e659e77f7aa0ab382cce
"""AC-TRANS-004: with no <repo_root>/gen/conv-records/, read_transcript loads
conv-records from the tool root and still returns a proper conversation."""

from pathlib import Path

import transcript_reader


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def test_ac_trans_004_conv_records_loaded_from_tool_root(tmp_path):
    # An empty repo_root with no gen subdirectory at all.
    r = tmp_path / "r"
    r.mkdir()
    assert list(r.iterdir()) == []
    assert not (r / "gen").exists()

    # The transcript file lives outside the repo_root.
    src_dir = tmp_path / "src"
    src_dir.mkdir()
    path = src_dir / "c.srt"
    path.write_bytes(
        "1\n00:00:01,000 --> 00:00:02,000\nCy: Hello\n".encode("utf-8")
    )

    conv = transcript_reader.read_transcript(
        str(path), "sources/c.srt", repo_root=str(r)
    )

    messages = field(conv, "messages")
    assert len(messages) == 1
    message = messages[0]
    assert field(message, "sender") == "speaker:Cy"
    assert field(message, "text") == "Hello"

    # The repo_root was left untouched: nothing was created there.
    assert not (r / "gen").exists()

    # Sanity: the tool root (parent of the gen directory holding
    # transcript_reader.py) is where conv-records must have come from.
    gen = next(
        (p for p in Path(transcript_reader.__file__).resolve().parents
         if p.name == "gen"),
        None,
    )
    assert gen is not None