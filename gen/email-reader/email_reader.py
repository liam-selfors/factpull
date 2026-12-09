"""Email Reader: reads .eml and .mbox files into conversations, one per thread."""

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

__all__ = ["read_email", "clean_body", "html_to_text", "EmailReadError"]


class EmailReadError(Exception):
    """Raised when a file is not an email file or cannot be read."""


# ---------------------------------------------------------------------------
# Dependency loading
# ---------------------------------------------------------------------------

_DEP_SLUG = "conv-records"
_DEP_MODULE = "conv_records"


def _tool_root():
    p = os.path.dirname(os.path.abspath(__file__))
    while True:
        if os.path.basename(p) == "gen":
            return os.path.dirname(p)
        parent = os.path.dirname(p)
        if parent == p:
            return p
        p = parent


def _load_conv_records(repo_root):
    d = os.path.join(repo_root, "gen", _DEP_SLUG)
    if not os.path.isdir(d):
        d = os.path.join(_tool_root(), "gen", _DEP_SLUG)
    target = os.path.realpath(os.path.join(d, _DEP_MODULE + ".py"))
    existing = sys.modules.get(_DEP_MODULE)
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and os.path.realpath(existing_file) == target:
            return existing
    spec = importlib.util.spec_from_file_location(_DEP_MODULE, target)
    module = importlib.util.module_from_spec(spec)
    sys.modules[_DEP_MODULE] = module
    spec.loader.exec_module(module)
    return module


# ---------------------------------------------------------------------------
# clean_body
# ---------------------------------------------------------------------------

_WROTE_RE = re.compile(r"On .+ wrote:")


def clean_body(text: str) -> str:
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    lines = text.split("\n")
    for i, line in enumerate(lines):
        if (
            line == "-- "
            or line == "--"
            or _WROTE_RE.fullmatch(line.rstrip())
            or line.startswith("-----Original Message-----")
            or line.startswith("----- Forwarded by")
        ):
            lines = lines[:i]
            break
        if line.startswith("To:\t"):
            kept = lines[:i]
            dropped = 0
            while kept and dropped < 2 and kept[-1].strip():
                kept.pop()
                dropped += 1
            lines = kept
            break
    lines = [ln for ln in lines if not ln.lstrip().startswith(">")]
    lines = [ln.rstrip() for ln in lines]
    out = "\n".join(lines)
    out = re.sub(r"\n{3,}", "\n\n", out)
    return out.strip()


# ---------------------------------------------------------------------------
# html_to_text
# ---------------------------------------------------------------------------

_BLOCK_TAGS = {"p", "div", "li", "tr", "h1", "h2", "h3", "h4", "h5", "h6"}
_SKIP_TAGS = {"script", "style"}


class _TextExtractor(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parts = []
        self.skip = 0

    def handle_starttag(self, tag, attrs):
        if tag in _SKIP_TAGS:
            self.skip += 1
        elif tag == "br" or tag in _BLOCK_TAGS:
            self.parts.append("\n")

    def handle_endtag(self, tag):
        if tag in _SKIP_TAGS:
            if self.skip:
                self.skip -= 1
        elif tag in _BLOCK_TAGS:
            self.parts.append("\n")

    def handle_data(self, data):
        if not self.skip:
            self.parts.append(data)


def html_to_text(html: str) -> str:
    parser = _TextExtractor()
    parser.feed(html)
    parser.close()
    text = "".join(parser.parts).replace("\u00a0", " ")
    lines = [re.sub(r"[ \t]+", " ", ln).strip() for ln in text.split("\n")]
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# read_email
# ---------------------------------------------------------------------------

_PREFIX_RE = re.compile(r"^(?:(?:re|fwd|fw):\s*)+", re.IGNORECASE)


def _strip_prefixes(subject):
    return _PREFIX_RE.sub("", subject.strip()).strip()


def _header(msg, name):
    value = msg.get(name)
    if value is None:
        return None
    return str(value)


def _sent_at(msg):
    raw = _header(msg, "Date")
    if raw is None:
        return None
    try:
        dt = email.utils.parsedate_to_datetime(raw)
    except (TypeError, ValueError, IndexError, OverflowError):
        return None
    if dt is None:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _body_text(msg):
    html_part = None
    for part in msg.walk():
        if part.is_multipart():
            continue
        ctype = part.get_content_type()
        if ctype == "text/plain":
            return clean_body(part.get_content())
        if ctype == "text/html" and html_part is None:
            html_part = part
    if html_part is not None:
        return clean_body(html_to_text(html_part.get_content()))
    return ""


def _addresses(msg, name):
    values = [str(v) for v in (msg.get_all(name) or [])]
    return email.utils.getaddresses(values)


def _read_messages(path):
    ext = os.path.splitext(path)[1].lower()
    if ext == ".eml":
        try:
            with open(path, "rb") as fh:
                data = fh.read()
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
                return list(box.itervalues())
            finally:
                box.close()
        except (OSError, mailbox.Error) as exc:
            raise EmailReadError(f"cannot read email file: {path}") from exc
    raise EmailReadError(f"not an email file: {path}")


def read_email(path: str, source_id: str, *, repo_root: str = ".") -> list:
    cr = _load_conv_records(repo_root)
    raw_messages = _read_messages(path)

    infos = []
    for n, msg in enumerate(raw_messages, start=1):
        mid = (_header(msg, "Message-ID") or "").strip()
        if not mid:
            mid = f"{source_id}#{n}"
        in_reply_to = (_header(msg, "In-Reply-To") or "").strip()
        refs = (_header(msg, "References") or "").split()
        if in_reply_to:
            reply_to = in_reply_to
        elif refs:
            reply_to = refs[-1]
        else:
            reply_to = None
        if refs:
            root = refs[0]
        elif in_reply_to:
            root = in_reply_to
        else:
            root = None
        subject = _header(msg, "Subject")
        from_addrs = [a for _, a in _addresses(msg, "From") if a]
        sender = from_addrs[0].lower() if from_addrs else ""
        infos.append(
            {
                "n": n,
                "msg": msg,
                "message_id": mid,
                "reply_to": reply_to,
                "root": root,
                "subject": subject,
                "sender": sender,
                "sent_at": _sent_at(msg),
            }
        )

    # Subject threading for messages with neither header.
    by_key = {}
    for info in infos:
        if info["root"] is not None:
            continue
        key = re.sub(
            r"\s+", " ", _strip_prefixes(info["subject"] or "").lower()
        )
        if not key:
            info["root"] = info["message_id"]
            continue
        by_key.setdefault(key, []).append(info)
    for group in by_key.values():
        first = min(
            group,
            key=lambda i: (i["sent_at"] is None, i["sent_at"] or "", i["n"]),
        )
        for info in group:
            info["root"] = first["message_id"]

    groups = {}
    for info in infos:
        groups.setdefault(info["root"], []).append(info)

    conversations = []
    for root, group in groups.items():
        first_subject = group[0]["subject"]
        title = None if first_subject is None else _strip_prefixes(first_subject)
        ordered = sorted(
            group,
            key=lambda i: (i["sent_at"] is None, i["sent_at"] or "", i["n"]),
        )
        messages = [
            cr.Message(
                message_id=i["message_id"],
                conversation_id=root,
                sender=i["sender"],
                sent_at=i["sent_at"],
                reply_to=i["reply_to"],
                text=_body_text(i["msg"]),
                location=f"message {i['n']}",
            )
            for i in ordered
        ]
        order = []
        names = {}
        for i in ordered:
            for header in ("From", "To", "Cc"):
                for name, addr in _addresses(i["msg"], header):
                    if not addr:
                        continue
                    addr = addr.lower()
                    if addr not in names:
                        order.append(addr)
                        names[addr] = ""
                    if not names[addr] and name.strip():
                        names[addr] = name.strip()
        participants = [
            cr.Participant(
                participant_id=a,
                display_name=names[a] or a,
                email=a,
                handle=None,
            )
            for a in order
        ]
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
