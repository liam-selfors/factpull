"""Email Reader: reads .eml files and .mbox mailboxes into conversations."""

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


class EmailReadError(Exception):
    pass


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
            return None
        p = parent


def _load_conv_records(repo_root):
    d = os.path.join(repo_root, "gen", _DEP_SLUG)
    if not os.path.isdir(d):
        d = os.path.join(_tool_root(), "gen", _DEP_SLUG)
    path = os.path.realpath(os.path.join(d, _DEP_MODULE + ".py"))
    existing = sys.modules.get(_DEP_MODULE)
    existing_file = getattr(existing, "__file__", None) if existing is not None else None
    if existing_file and os.path.realpath(existing_file) == path:
        return existing
    spec = importlib.util.spec_from_file_location(_DEP_MODULE, path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[_DEP_MODULE] = mod
    spec.loader.exec_module(mod)
    return mod


def _get(obj, name):
    if isinstance(obj, dict):
        return obj.get(name)
    return getattr(obj, name, None)


# ---------------------------------------------------------------------------
# clean_body
# ---------------------------------------------------------------------------

_WROTE_RE = re.compile(r"On .+ wrote:")
_RULE_RE = re.compile(r"[-_]{10,}")
_BLANKS_RE = re.compile(r"\n{3,}")


def clean_body(text):
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    lines = text.split("\n")
    for i, line in enumerate(lines):
        s = line.strip()
        if (
            line in ("-- ", "--")
            or _WROTE_RE.fullmatch(s)
            or s.startswith("-----Original Message-----")
            or s.startswith("----- Forwarded by")
            or _RULE_RE.fullmatch(s)
        ):
            lines = lines[:i]
            break
        if line.lstrip(" ").startswith("To:\t"):
            kept = lines[:i]
            dropped = 0
            while dropped < 2 and kept and kept[-1].strip():
                kept.pop()
                dropped += 1
            lines = kept
            break
    lines = [ln for ln in lines if not ln.lstrip().startswith(">")]
    out = "\n".join(ln.rstrip() for ln in lines)
    out = _BLANKS_RE.sub("\n\n", out)
    return out.strip()


# ---------------------------------------------------------------------------
# html_to_text
# ---------------------------------------------------------------------------

_BLOCK_TAGS = {"p", "div", "li", "tr", "h1", "h2", "h3", "h4", "h5", "h6"}
_SKIP_TAGS = {"script", "style"}
_SPACES_RE = re.compile(r"[ \t]+")


class _TextParser(HTMLParser):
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
            self.skip = max(0, self.skip - 1)
        elif tag in _BLOCK_TAGS:
            self.parts.append("\n")

    def handle_data(self, data):
        if not self.skip:
            self.parts.append(data)


def html_to_text(html):
    parser = _TextParser()
    parser.feed(html)
    parser.close()
    text = "".join(parser.parts).replace("\xa0", " ")
    return "\n".join(_SPACES_RE.sub(" ", ln).strip() for ln in text.split("\n"))


# ---------------------------------------------------------------------------
# read_email
# ---------------------------------------------------------------------------

_PREFIX_RE = re.compile(r"^(?:(?:re|fwd|fw): *)+", re.IGNORECASE)
_WS_RE = re.compile(r"\s+")
_ANGLE_RE = re.compile(r"<[^>]*>")


def _strip_prefixes(subject):
    return _PREFIX_RE.sub("", subject).strip()


def _header(msg, name):
    v = msg.get(name)
    return "" if v is None else str(v)


def _read_messages(path):
    ext = os.path.splitext(path)[1].lower()
    if ext == ".eml":
        try:
            with open(path, "rb") as f:
                data = f.read()
        except OSError:
            raise EmailReadError(path)
        return [email.message_from_bytes(data, policy=email.policy.default)]
    if ext == ".mbox":
        try:
            mb = mailbox.mbox(path, create=False)
            try:
                raw = [mb.get_bytes(k) for k in mb.iterkeys()]
            finally:
                mb.close()
        except (OSError, mailbox.Error):
            raise EmailReadError(path)
        return [email.message_from_bytes(b, policy=email.policy.default) for b in raw]
    raise EmailReadError(path)


def _sent_at(msg):
    raw = msg.get("Date")
    if raw is None:
        return None
    try:
        dt = email.utils.parsedate_to_datetime(str(raw))
    except (TypeError, ValueError, IndexError, OverflowError):
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _addresses(msg, name):
    out = []
    for h in msg.get_all(name) or []:
        for a in getattr(h, "addresses", ()):
            addr = (a.addr_spec or "").lower()
            if addr:
                out.append((addr, a.display_name or ""))
    return out


def _text(msg):
    part = msg.get_body(preferencelist=("plain",))
    if part is not None:
        return clean_body(part.get_content())
    part = msg.get_body(preferencelist=("html",))
    if part is not None:
        return clean_body(html_to_text(part.get_content()))
    return ""


def _sort_key(info):
    return (info["sent_at"] is None, info["sent_at"] or "", info["n"])


def read_email(path, source_id, *, repo_root="."):
    cr = _load_conv_records(repo_root)
    msgs = _read_messages(path)

    infos = []
    for n, msg in enumerate(msgs, start=1):
        mid = _header(msg, "Message-ID").strip() or "%s#%d" % (source_id, n)
        irt = _header(msg, "In-Reply-To").strip()
        refs = _header(msg, "References").split()
        reply_to = irt or (refs[-1] if refs else None)
        root = refs[0] if refs else irt
        subj = msg.get("Subject")
        subj = None if subj is None else str(subj)
        froms = _addresses(msg, "From")
        infos.append({
            "n": n,
            "msg": msg,
            "message_id": mid,
            "reply_to": reply_to,
            "root": root,
            "subject": subj,
            "key": _WS_RE.sub(" ", _strip_prefixes(subj or "")).lower(),
            "sender": froms[0][0] if froms else "",
            "froms": froms,
            "sent_at": _sent_at(msg),
        })

    # Subject threading for messages without reply headers.
    groups = {}
    for info in infos:
        if not info["root"]:
            if info["key"]:
                groups.setdefault(info["key"], []).append(info)
            else:
                info["root"] = info["message_id"]
    for members in groups.values():
        root = min(members, key=_sort_key)["message_id"]
        for info in members:
            info["root"] = root

    convs = {}
    for info in infos:
        convs.setdefault(info["root"], []).append(info)

    result = []
    for root, members in convs.items():
        first = members[0]
        ordered = sorted(members, key=_sort_key)
        messages = [
            cr.Message(
                message_id=i["message_id"],
                conversation_id=root,
                sender=i["sender"],
                sent_at=i["sent_at"],
                reply_to=i["reply_to"],
                text=_text(i["msg"]),
                location="message %d" % i["n"],
            )
            for i in ordered
        ]

        order = []
        names = {}
        xfrom = {}
        for i in ordered:
            for hname in ("From", "To", "Cc"):
                addrs = i["froms"] if hname == "From" else _addresses(i["msg"], hname)
                for addr, display in addrs:
                    if addr not in names:
                        order.append(addr)
                        names[addr] = ""
                    if not names[addr] and display:
                        names[addr] = display
                    if hname == "From" and addr not in xfrom:
                        xfrom[addr] = _ANGLE_RE.sub("", _header(i["msg"], "X-From")).strip()
        participants = [
            cr.Participant(
                participant_id=a,
                display_name=names[a] or xfrom.get(a) or a,
                email=a,
                handle=None,
            )
            for a in order
        ]

        title = None if first["subject"] is None else _strip_prefixes(first["subject"])
        result.append(cr.Conversation(
            conversation_id=root,
            source_id=source_id,
            medium="email",
            title=title,
            started_at=cr.started_at(messages),
            participants=participants,
            messages=messages,
        ))
    return result
