#!/usr/bin/env python3
"""ami_to_vtt.py: turn one AMI Meeting Corpus meeting into a WebVTT transcript.

HAND-AUTHORED SAMPLE TOOL, not a spec-driven component. Reads the AMI manual
annotations (words/ and segments/ from ami_public_manual_1.6.2.zip,
CC BY 4.0) and writes one cue per transcriber segment, with the speaker's
scenario role as a <v> voice tag, as Zoom or Teams would export it.

Usage: ami_to_vtt.py ANNOTATIONS_DIR MEETING_ID OUT.vtt
"""
from __future__ import annotations

import re
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

NITE = "{http://nite.sourceforge.net/}"
ROLES = {"PM": "Project Manager", "ID": "Industrial Designer",
         "UI": "User Interface Designer", "ME": "Marketing Expert"}


def _ts(seconds: float) -> str:
    ms = round(seconds * 1000)
    h, ms = divmod(ms, 3_600_000)
    m, ms = divmod(ms, 60_000)
    s, ms = divmod(ms, 1000)
    return f"{h:02d}:{m:02d}:{s:02d}.{ms:03d}"


def _roles(root: Path, meeting: str) -> dict[str, str]:
    tree = ET.parse(root / "corpusResources" / "meetings.xml")
    for m in tree.getroot():
        if m.get("observation") == meeting:
            return {s.get("nxt_agent"): ROLES.get(s.get("role"), s.get("role")) for s in m}
    raise SystemExit(f"meeting {meeting} not in meetings.xml")


def cues(root: Path, meeting: str) -> list[tuple[float, float, str, str]]:
    out = []
    for agent, role in _roles(root, meeting).items():
        words = ET.parse(root / "words" / f"{meeting}.{agent}.words.xml").getroot()
        order = [w for w in words if w.tag == "w"]
        index = {w.get(NITE + "id"): i for i, w in enumerate(order)}
        segs = ET.parse(root / "segments" / f"{meeting}.{agent}.segments.xml").getroot()
        for seg in segs:
            child = seg.find(NITE + "child")
            if child is None:
                continue
            ids = re.findall(r"id\(([^)]+)\)", child.get("href"))
            if not ids or ids[0] not in index:
                continue
            lo = index[ids[0]]
            hi = index.get(ids[-1], lo)
            text = ""
            for w in order[lo:hi + 1]:
                t = w.text or ""
                text += t if w.get("punc") == "true" else (" " + t)
            text = text.strip()
            if text:
                out.append((float(seg.get("transcriber_start")), float(seg.get("transcriber_end")), role, text))
    return sorted(out)


def main(argv: list[str]) -> int:
    root, meeting, dest = Path(argv[0]), argv[1], Path(argv[2])
    lines = ["WEBVTT", "", f"NOTE AMI Meeting Corpus {meeting}, CC BY 4.0, converted by tools/samples/ami_to_vtt.py", ""]
    for n, (start, end, role, text) in enumerate(cues(root, meeting), 1):
        lines += [str(n), f"{_ts(start)} --> {_ts(end)}", f"<v {role}>{text}</v>", ""]
    dest.write_text("\n".join(lines), encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
