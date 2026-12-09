"""Email Reader: reads .eml and .mbox files into conversations."""

import email
import email.policy
import email.utils
import importlib.util
import mailbox
import os
import re
import sys
from datetime import timezone
from html.parser import HTMLParser

_DEP_SLUG = "conv-records"
_DEP_MODULE = "conv_records"

_PREFIX_RE = re.compile(r"^(?:(?:re|fwd|fw): *)+", re.IGNORECASE)
_WROTE_RE = re.compile(r"On .+ wrote:")
_RULE_RE = re.compile(r"[-_]{10,}")
_BLANKS_RE = re.compile(r"\n{3,}")
_SPACES_RE = re.compile(r"[ \t]+")
_ANGLE_RE = re.compile(r"<[^>]*>")
_AT_RE = re.compile(r"@.*")

_BLOCK_TAGS = {"p", "div", "li", "tr", "h1", "h2", "h3", "h4", "h5", "h6"}
_SKIP_TAGS = {"script", "style"}


class EmailReadError(Exception):
    pass


def _tool_root():
    here = os.path.dirname(os.path.abspath(__file__))
    while True:
        if os.path.basename(here) == "gen":
            return os.path.dirname(here)
        parent = os.path.dirname(here)
        if parent == here:
            return here
        here = parent


def _load_conv_records(repo_root):
    dep_dir = os.path.join(repo_root, "gen", _DEP_SLUG)
    if not os.path.isdir(dep_dir):
        dep_dir = os.path.join(_tool_root(), "gen", _DEP_SLUG)
    path = os.path.realpath(os.path.join(dep_dir, _DEP_MODULE + ".py"))
    existing = sys.modules.get(_DEP_MODULE)
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and os.path.realpath(existing_file) == path:
            return existing
    spec = importlib.util.spec_from_file_location(_DEP_MODULE, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[_DEP_MODULE] = module
    spec.loader.exec_module(module)
    return module


def _get(obj, name):
    if isinstance(obj, dict):
        return obj[name]
    return getattr(obj, name)


def clean_body(text):
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    lines = text.split("\n")
    kept = lines
    for i, line in enumerate(lines):
        s = line.strip()
        if (
            line in ("-- ", "--")
            or _WROTE_RE.fullmatch(s)
            or s.startswith("-----Original Message-----")
            or s.startswith("----- Forwarded by")
            or _RULE_RE.fullmatch(s)
        ):
            kept = lines[:i]
            break
        if line.lstrip(" ").startswith("To:\t"):
            kept = lines[:i]
            dropped = 0
            while kept and dropped < 2 and kept[-1].strip():
                kept.pop()
                dropped += 1
            break
    kept = [ln for ln in kept if not ln.lstrip().startswith(">")]
    result = "\n".join(ln.rstrip() for ln in kept)
    result = _BLANKS_RE.sub("\n\n", result)
    return result.strip()


class _TextParser(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parts = []
        self.skip = False

    def handle_starttag(self, tag, attrs):
        if tag in _SKIP_TAGS:
            self.skip = True
        elif tag == "br" or tag in _BLOCK_TAGS:
            self.parts.append("\n")

    def handle_endtag(self, tag):
        if tag in _SKIP_TAGS:
            self.skip = False
        elif tag in _BLOCK_TAGS:
            self.parts.append("\n")

    def handle_data(self, data):
        if not self.skip:
            self.parts.append(data)


def html_to_text(html):
    parser = _TextParser()
    parser.feed(html)
    parser.close()
    text = "".join(parser.parts).replace("\u00a0", " ")
    lines = [_SPACES_RE.sub(" ", ln).strip() for ln in text.split("\n")]
    return "\n".join(lines)


def _strip_prefixes(subject):
    return _PREFIX_RE.sub("", subject).strip()


def _header(msg, name):
    value = msg.get(name)
    return "" if value is None else str(value)


def _addresses(msg, name):
    values = [str(v) for v in msg.get_all(name, [])]
    return email.utils.getaddresses(values)


def _sent_at(msg):
    value = msg.get("Date")
    if value is None:
        return None
    try:
        dt = email.utils.parsedate_to_datetime(str(value))
    except (TypeError, ValueError, IndexError, OverflowError):
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _body_text(msg):
    for part in msg.walk():
        if part.get_content_type() == "text/plain":
            return clean_body(part.get_content())
    for part in msg.walk():
        if part.get_content_type() == "text/html":
            return clean_body(html_to_text(part.get_content()))
    return ""


def _clean_x_from(value):
    s = _ANGLE_RE.sub("", value)
    s = _AT_RE.sub("", s)
    s = s.replace('"', "").strip()
    if s.count(",") == 1:
        last, first = s.split(",")
        s = first.strip() + " " + last.strip()
    return s


def _read_messages(path):
    ext = os.path.splitext(path)[1].lower()
    if ext == ".eml":
        try:
            with open(path, "rb") as f:
                data = f.read()
        except OSError as exc:
            raise EmailReadError(f"cannot read email file: {path}") from exc
        return [email.message_from_bytes(data, policy=email.policy.default)]
    if ext == ".mbox":
        try:
            box = mailbox.mbox(
                path,
                factory=lambda f: email.message_from_binary_file(
                    f, policy=email.policy.default
                ),
                create=False,
            )
            try:
                return list(box)
            finally:
                box.close()
        except (OSError, mailbox.Error) as exc:
            raise EmailReadError(f"cannot read mailbox: {path}") from exc
    raise EmailReadError(f"unsupported email file: {path}")


def read_email(path, source_id, *, repo_root="."):
    cr = _load_conv_records(repo_root)
    msgs = _read_messages(path)

    records = []
    for n, msg in enumerate(msgs, start=1):
        message_id = _header(msg, "Message-ID").strip() or f"{source_id}#{n}"
        in_reply_to = _header(msg, "In-Reply-To").strip()
        refs = _header(msg, "References").split()
        reply_to = in_reply_to or (refs[-1] if refs else None)
        root = refs[0] if refs else (in_reply_to or None)
        subject = msg.get("Subject")
        subject = None if subject is None else str(subject)
        key = " ".join(_strip_prefixes(subject or "").lower().split())
        froms = _addresses(msg, "From")
        sender = froms[0][1].lower() if froms else ""
        records.append(
            {
                "index": n,
                "msg": msg,
                "message_id": message_id,
                "reply_to": reply_to,
                "root": root,
                "key": key,
                "subject": subject,
                "sender": sender,
                "sent_at": _sent_at(msg),
                "text": _body_text(msg),
            }
        )

    def time_key(r):
        return (r["sent_at"] is None, r["sent_at"] or "", r["index"])

    by_key = {}
    for r in records:
        if r["root"] is None:
            if r["key"]:
                by_key.setdefault(r["key"], []).append(r)
            else:
                r["root"] = r["message_id"]
    for group in by_key.values():
        root = min(group, key=time_key)["message_id"]
        for r in group:
            r["root"] = root

    threads = {}
    for r in records:
        threads.setdefault(r["root"], []).append(r)

    conversations = []
    for root, group in threads.items():
        ordered = sorted(group, key=time_key)
        messages = [
            cr.Message(
                message_id=r["message_id"],
                conversation_id=root,
                sender=r["sender"],
                sent_at=r["sent_at"],
                reply_to=r["reply_to"],
                text=r["text"],
                location=f"message {r['index']}",
            )
            for r in ordered
        ]

        order = []
        names = {}
        x_froms = {}
        for r in ordered:
            msg = r["msg"]
            for header in ("From", "To", "Cc"):
                for name, addr in _addresses(msg, header):
                    addr = addr.lower()
                    if not addr:
                        continue
                    if addr not in names:
                        order.append(addr)
                        names[addr] = ""
                    if not names[addr] and name.strip():
                        names[addr] = name.strip()
                    if header == "From" and addr not in x_froms:
                        x_froms[addr] = _clean_x_from(_header(msg, "X-From"))
        participants = [
            cr.Participant(
                participant_id=addr,
                display_name=names[addr] or x_froms.get(addr) or addr,
                email=addr,
                handle=None,
            )
            for addr in order
        ]

        first_subject = group[0]["subject"]
        title = None if first_subject is None else _strip_prefixes(first_subject)

        conversations.append(
            cr.Conversation(
                conversation_id=root,
                source_id=source_id,
                medium="email",
                title=title,
                started_at=cr.started_at(messages),
                participants=participants,
                messages=messages,
            )
        )
    return conversations
