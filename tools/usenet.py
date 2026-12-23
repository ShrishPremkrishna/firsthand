"""Usenet: tens of thousands of newsgroups, 1981 to about 2013, kept whole by the Internet Archive.

Each group is one file. Google numbered these messages, and those numbers turn into the message's address in Google Groups.
"""
import base64
import contextlib
import email
import gzip
import html
import json
import quopri
import re
import shutil
import time
import urllib.error
import urllib.parse
import zipfile
from email.errors import HeaderParseError
from email.header import decode_header
from email.utils import parsedate_tz, mktime_tz

from . import library, web

# Groups nobody needs for a story, some of them holding what it's a crime to hold. Where a word is also part of an innocent name, the pattern says so.
NEVER = re.compile("|".join((
    # Pictures and sexual material.
    r"binar|\bsex|\.sex|celebsex|francosexe|sesso|erot(ic|i[ek]|yc)|porn|pictures|\bxxx|hentai|masturb|gangbang|pussy|voyeur|zoophil|prostitut|bestiality|incest",
    r"nud(e|ity|is[mt])|naturis[mt]|(?<!penguin-)(?<!cow-)fetish|pantyhose|bondage|bdsm|femdom|master-slave|(?<!parenting\.)spanking|swinger|(cam|tiny)girls|gaycams",
    # Personal advertisements.
    r"personals|personal-ads|personal\.(bondage|lover)|(homos|annonces)\.(rencontres|annonces)|(soc|gesellschaft|anzeigen|gay-net|miteinander)\.kontakte|kontakt\.gay|contact\.homo",
    # Children, and anywhere the young meet or write to each other. Parents' and support groups are somewhere else.
    r"lolita|pre-?teen|pedo|paedo|molest|boy-?love|girl-?love|forsale\.children|young\.celeb|diaper-play|kids-talk|kid(cafe|forum)|kidlink\.response",
    r"(?<!parent-)(?<!parents-)(?<!depression\.)\b(gay)?teens?\b(?!\.parents)|\bteenage|k12\.chat(?!\.teacher)|chat\.students|students\.highschool|schueler\.kontakte",
    r"jugend\.(talk|kontakte)|talk\.jugend|jongeren|puhe\.nuoret|jovens|mex\.joven|it\.giovani|(^be|freenet|moldova|club)\.youth",
    # Names that are abuse, most of them about somebody real.
    r"fuck|\bcunt|asshole|fagg?ot|\bfags\b|fag-lamer|nigger|\bpakis\b|whore|\bsluts?\b|\btwat|\bcocks?\b|cocksuck|limpdick|penis|\btits\b|boob|fan\.breasts|pigboy|poofter|rape\.rape|^alt\.rape",
    r"\bidiot\.|an\.idiot|\bbonehead\.|\bkook\.|\bkooks\.\w+-|\bliar\.|\bloser\.|\blamers\.\w+-|\bjerk\.|\bscum\.\w+-|stupid-ass\.|spank\.|nick\.sucks|is\.gay\b|hairy\.gays",
    r"homosexual\.(?!lesbian|music)|flame\.(james|jay|tim|david|karl)\b|(?<!dinosaur\.)(?<!barney\.)(?<!wesley\.)(?<!crusher\.)(?<!binks\.)(?<!majors\.)die\.die\.die",
)), re.I)


def link(number):
    return base64.urlsafe_b64encode((number & (2**64 - 1)).to_bytes(8, "big")).decode().rstrip("=")


def words(raw):
    try:
        return "".join(t if isinstance(t, str) else t.decode(c or "latin-1", "replace") for t, c in decode_header(raw))
    except (LookupError, ValueError, HeaderParseError):  # a subject that says it's encoded and isn't
        return raw


def when(head):
    """A message's own date header, as UTC. Old clocks were often wrong, so treat one odd date as a mistake until something agrees."""
    d = head.get("date", "")
    t = parsedate_tz(d)
    try:
        if t and t[0] < 1970:
            t = (t[0] + (1900 if t[0] >= 70 else 2000),) + t[1:] if t[0] < 100 else None
        if t:
            return time.strftime("%Y-%m-%d %H:%M", time.gmtime(mktime_tz(t)))
    except (ValueError, OverflowError):
        pass
    m = re.search(r"((?:19|20)\d\d)[/-](\d\d?)[/-](\d\d?)", d)
    return f"{m[1]}-{int(m[2]):02}-{int(m[3]):02} 00:00" if m else ""


def text(head, raw):
    """The words of a message. Attached files are dropped, never decoded."""
    kind, how = head.get("content-type", "").lower(), head.get("content-transfer-encoding", "").lower()
    if "multipart/" in kind or ("base64" in how and "text/" in kind):
        m = email.message_from_bytes(b"Content-Type: " + head.get("content-type", "").encode("latin-1", "replace") +
                                     b"\nContent-Transfer-Encoding: " + how.encode("latin-1", "replace") + b"\n\n" + raw)
        part = next((p for p in m.walk() if p.get_content_type() == "text/plain"), None) or next((p for p in m.walk() if p.get_content_type() == "text/html"), None)
        if part is None:
            return ""
        raw, kind = part.get_payload(decode=True) or b"", (part.get("content-type") or "").lower()
    elif "quoted-printable" in how:
        raw = quopri.decodestring(raw)
    set_ = re.search(r'charset="?([\w.-]+)', kind)
    try:
        s = raw.decode(set_[1] if set_ else "utf-8")
    except (LookupError, UnicodeDecodeError):
        s = raw.decode("cp1252", "replace")
    if "text/html" in kind:
        s = html.unescape(re.sub(r"<[^>]+>", "", re.sub(r"(?i)<br\s*/?>|</p>", "\n", s)))
    if "\nbegin " in s or s.startswith("begin "):
        s = re.sub(r"(?ms)^begin \d{3} \S.*?^end\s*$", "[attached file left out]", s)
    s = re.sub(r"(?m)(?:^\S{60,}\r?\n){4,}", "[attached file left out]\n", s)
    return s.replace("\r", "")


def messages(stream):
    """Split one long mbox into messages without holding it all in memory."""
    rest, mark = b"", re.compile(rb"(?m)^From (-?\d+|\S+ .*\d{4})\r?\n(?=[\w-]+: )")
    while True:
        chunk = stream.read(1 << 24)
        rest += chunk
        starts = list(mark.finditer(rest))
        last = len(starts) if not chunk else len(starts) - 1
        for i in range(last):
            yield int(starts[i][1]) if re.fullmatch(rb"-?\d+", starts[i][1]) else 0, rest[starts[i].end():starts[i + 1].start() if i + 1 < len(starts) else len(rest)]
        if not chunk:
            return
        rest = rest[starts[-1].start():] if starts else rest


def get(group, say=print):
    if NEVER.search(group):
        raise SystemExit(f"{group}: firsthand does not collect picture, sex or personals groups, groups where the young meet, or ones named to abuse somebody.")
    a, whole, note = library.Adder(group, "usenet"), False, ""
    try:
        whole = 0 < load(a, group, f"usenet-{group.split('.')[0]}", f"{group}.mbox.zip", say) < FULL
    except urllib.error.HTTPError as e:
        if e.code != 404:
            raise
    if not whole:
        # A second collection begins in 2003. It fills part of what the first is missing.
        got = json.loads(web.get(f"https://archive.org/metadata/usenet-{group}/files")).get("result", [])
        files = [x["name"] for x in got if x["name"].endswith(".mbox.gz")]
        if not files and not a.seen:
            a.db.execute("delete from places where place = ? and not exists (select 1 from posts where place = ?)", (group, group))
            a.db.commit()
            raise SystemExit("the Internet Archive has no messages from this group. That's a gap in the record, not a sign that nobody said anything.")
        for f in files:
            load(a, group, f"usenet-{group}", f, say)
        note = "CUT OFF: the archive doesn't have all of this group. Years with few messages below, or none, are holes in the record, not silence. " \
               "Some links go to a collection, not to the message"
    a.state("done", note)
    say(f"{group}: {a.seen:,} messages, {a.new:,} new to the library" + (f"\n    {note}" if note else ""))


FULL = 499_000_000  # the first collection stops each group's file at about 500 MB, newest first


def load(a, group, item, name, say):
    """Add one file of messages. Returns how big it is unpacked, or 0 if there's nothing in it."""
    into = library.HERE / "library" / "fetched" / name

    def starting(size):
        # In the library a group takes about four times what it does packed, and the packed file is here too until it's been read.
        free = shutil.disk_usage(library.FILE.parent).free
        if free < size * 6 + 5e8:
            raise SystemExit(f"needs about {size * 6 / 1e9:.1f} GB and this disk has {free / 1e9:.1f} GB free. Nothing was fetched. Make room, or take a smaller group.")
        say(f"{group}: fetching {size / 1e6:.0f} MB")
    web.download(f"https://archive.org/download/{item}/{urllib.parse.quote(name)}", into, starting)
    if into.stat().st_size < 1000:
        into.unlink()
        return 0
    with contextlib.ExitStack() as opened:
        if name.endswith(".zip"):
            z = opened.enter_context(zipfile.ZipFile(into))
            f = opened.enter_context(z.open(z.infolist()[0]))
            unpacked = z.infolist()[0].file_size
        else:
            f = opened.enter_context(gzip.open(into))
            unpacked = into.stat().st_size
        for number, raw in messages(f):
            h, _, body = raw.replace(b"\r\n", b"\n").partition(b"\n\n")
            head = {}
            for line in re.sub(rb"\n[ \t]+", b" ", h).decode("latin-1").split("\n"):
                k, _, v = line.partition(":")
                head.setdefault(k.lower(), v.strip())
            refs = re.findall(r"<[^>]+>", head.get("references", "") + " " + head.get("in-reply-to", ""))
            t = re.match(r"\w+,([0-9a-f]+)", head.get("x-google-thread", ""))
            who = re.search(r"[\w.+=-]+@[\w.-]+", head.get("from", ""))
            url = f"https://groups.google.com/g/{group}/c/{link(int(t[1], 16))}/m/{link(number)}" if t else \
                f"https://archive.org/details/{item}#" + library.opaque(head.get("message-id", ""))
            a.add(text(head, body), url, when(head), who[0] if who else head.get("from", ""), words(head.get("subject", "")),
                  thread="usenet:" + (t[1] if t else library.opaque((refs or [head.get("message-id", url)])[0])), parent=library.opaque(refs[-1] if refs else ""),
                  key=library.opaque(head.get("message-id") or url), network="usenet")
    into.unlink()
    return unpacked
