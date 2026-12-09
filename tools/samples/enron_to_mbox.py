#!/usr/bin/env python3
"""enron_to_mbox.py: collect Enron email threads into one .mbox file.

HAND-AUTHORED SAMPLE TOOL, not a spec-driven component. Walks a maildir
from the CMU Enron Email Dataset (enron_mail_20150507, released by FERC,
public domain), keeps the messages whose subject, with Re:/Fw:/Fwd:
prefixes removed, is one of the given subjects, drops duplicate
Message-IDs, and writes them in date order. Enron messages carry no
In-Reply-To or References headers, so they test subject threading.

Usage: enron_to_mbox.py MAILDIR OUT.mbox SUBJECT [SUBJECT ...]
"""
from __future__ import annotations

import email
import mailbox
import os
import re
import sys
from email import policy
from email.utils import parsedate_to_datetime


def _subject(m) -> str:
    return re.sub(r"^((re|fw|fwd)\s*:\s*)+", "", (m["Subject"] or "").strip(), flags=re.I).lower()


def main(argv: list[str]) -> int:
    maildir, dest, wanted = argv[0], argv[1], {s.lower() for s in argv[2:]}
    found = {}
    for root, _, files in os.walk(maildir):
        for f in sorted(files):
            with open(os.path.join(root, f), "rb") as fh:
                m = email.message_from_bytes(fh.read(), policy=policy.compat32)
            if _subject(m) in wanted and m["Message-ID"] not in found:
                found[m["Message-ID"]] = m
    box = mailbox.mbox(dest, create=True)
    box.lock()
    try:
        for m in sorted(found.values(), key=lambda m: parsedate_to_datetime(m["Date"])):
            box.add(m)
    finally:
        box.flush()
        box.unlock()
    print(f"{len(found)} messages")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
