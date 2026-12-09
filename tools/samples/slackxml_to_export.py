#!/usr/bin/env python3
"""slackxml_to_export.py: rebuild a Slack export zip from the disentangled-chat XML.

HAND-AUTHORED SAMPLE TOOL, not a spec-driven component. Reads one channel
file of "Software-related Slack Chats with Disentangled Conversations"
(Chatterjee and Damevski, MSR 2020, Zenodo 10.5281/zenodo.3627124), keeps
the messages of the given dates, and writes the layout Slack's own export
uses: users.json, channels.json and <channel>/<YYYY-MM-DD>.json. Each
disentangled conversation becomes a Slack thread: its first message is the
parent and the rest carry its thread_ts. User names are the dataset's own
pseudonyms; user ids are made up from them.

Usage: slackxml_to_export.py CHANNEL.xml OUT.zip DATE [DATE ...]
"""
from __future__ import annotations

import json
import sys
import xml.etree.ElementTree as ET
import zipfile
from collections import defaultdict
from datetime import datetime, timezone


def main(argv: list[str]) -> int:
    root = ET.parse(argv[0]).getroot()
    dest, dates = argv[1], set(argv[2:])
    channel = root.findtext("channel_name")
    users: dict[str, str] = {}
    days: dict[str, list] = defaultdict(list)
    parents: dict[str, str] = {}
    for m in root.findall("message"):
        stamp = m.findtext("ts")
        day = stamp[:10]
        if day not in dates:
            continue
        name = m.findtext("user") or "unknown"
        uid = users.setdefault(name, f"U{len(users) + 1:05d}")
        ts = "%.6f" % datetime.fromisoformat(stamp).replace(tzinfo=timezone.utc).timestamp()
        obj = {"type": "message", "user": uid, "text": m.findtext("text") or "", "ts": ts}
        conv = m.get("conversation_id")
        if conv in parents:
            obj["thread_ts"] = parents[conv]
        else:
            parents[conv] = ts
        days[day].append(obj)
    with zipfile.ZipFile(dest, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("channels.json", json.dumps([{"id": "C00001", "name": channel}], indent=2))
        z.writestr("users.json", json.dumps(
            [{"id": uid, "name": name.lower(), "real_name": name, "profile": {"display_name": name}}
             for name, uid in users.items()], indent=2))
        for day, msgs in sorted(days.items()):
            z.writestr(f"{channel}/{day}.json", json.dumps(msgs, indent=2, ensure_ascii=False))
    print(f"{sum(len(v) for v in days.values())} messages, {len(users)} users")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
