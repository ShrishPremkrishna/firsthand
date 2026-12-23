"""Polite fetching: obeys robots.txt, waits between requests to a host, never logs in."""
import codecs
import gzip
import http.client
import itertools
import json
import os
import re
import time
import urllib.error
import urllib.parse
import urllib.request
import zlib
from contextlib import contextmanager
from pathlib import Path

try:
    import fcntl
except ImportError:
    fcntl = None  # Windows: programs running side by side won't wait for each other

AGENT = "firsthand/0.2 (open-source forum reader; obeys robots.txt)"
TOKEN = "firsthand"
GAP = 1.1  # seconds between requests to one host
TURNS = Path(__file__).resolve().parent.parent / "library" / "turns"
# Archives whose robots.txt turns crawlers away and says, in the file itself, that programs fetching their data are welcome.
WELCOME = {"index.commoncrawl.org", "data.commoncrawl.org"}
_robots, _slow = {}, {}


# How many answers we may be waiting for from one host at once. The Internet Archive is slow to answer (ten seconds a page is ordinary)
# and asks programs to mind how often they ask, not how long it takes: so the gap between requests stays, and the waiting overlaps.
AT_ONCE = {"web.archive.org": 4}


@contextmanager
def _lock(name):
    TURNS.mkdir(parents=True, exist_ok=True)
    with open(TURNS / re.sub(r"[^\w.-]", "_", name), "a+") as f:
        if fcntl:
            fcntl.flock(f, fcntl.LOCK_EX)
        yield f


@contextmanager
def turn(host):
    """A gap between requests to a host, and only so many at a time, however many agents and programs are collecting."""
    places = AT_ONCE.get(host, 1)
    with _lock(host if places == 1 else f"{host}.{next(_place) % places}"):
        with _lock(f"{host}.last") as f:
            f.seek(0)
            last = f.read()
            time.sleep(min(60, max(0, float(last or 0) + max(GAP, _slow.get(host, 0)) - time.time())))
            _now(f)
        try:
            yield
        finally:
            if places == 1:
                with _lock(f"{host}.last") as f:
                    _now(f)


def _now(f):
    f.truncate(0)
    f.write(str(time.time()))
    f.flush()


_place = itertools.count(os.getpid())  # programs start at different places, so two of them don't queue for one while others are free


CHALLENGE = re.compile(r"Request unsuccessful\. Incapsula|<title>Just a moment\.\.\.|<title>Attention Required! \| Cloudflare|Checking your browser before|cf-challenge|captcha-delivery\.com|_Incapsula_Resource", re.I)


class Blocked(Exception):
    """The site asks programs not to read this address, in its robots.txt or by turning us away."""


class TooBig(ValueError):
    """The address answered with far more than a page. Not an OSError: asking again would only fetch it all again."""


class Unsure(OSError):
    """The site couldn't give its robots.txt just now, so there's no telling whether it lets programs in."""


class _Stay(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a):
        return None  # each hop is asked about and waited for like any other request


_opener = urllib.request.build_opener(_Stay)


def _ask(url, use, timeout, headers=None, hold=True):
    """Every request goes through here: is it allowed, is it our turn, and the same again wherever it's sent on to.

    `use` gets the answer. `hold` keeps other requests to that host waiting until it has finished reading.
    """
    try:
        return _follow(url, use, timeout, headers, hold)
    except http.client.HTTPException as e:  # Python doesn't count an answer that was cut off as a connection failing, so nothing would ask again
        raise OSError(f"{url} was cut off part-way ({type(e).__name__})") from None


SAFE = "%/:=&?~#+!$,;'@()*[]"


def ascii_address(url):
    """An address as it travels: é in a path becomes %C3%A9, and a name like bücher.example its xn-- form."""
    p = urllib.parse.urlsplit(url)
    host = p.netloc if p.netloc.isascii() else p.netloc.encode("idna").decode()
    return urllib.parse.quote(p._replace(netloc=host).geturl(), safe=SAFE)


def _follow(url, use, timeout, headers, hold):
    url = ascii_address(url)
    first = urllib.parse.urlsplit(url).netloc
    for _ in range(8):
        p = urllib.parse.urlsplit(url)
        try:
            rules = _rules(f"{p.scheme}://{p.netloc}")
        except Unsure:
            raise
        except OSError:
            # A site can send us on to a storage machine of its own that has no front page.
            if p.netloc == first or p.netloc.split(".")[-2:] != first.split(".")[-2:]:
                raise
            rules = []
        if not permitted(rules, (p.path or "/") + ("?" + p.query if p.query else "")):
            raise Blocked(url)
        request = urllib.request.Request(url, headers={"User-Agent": AGENT, "Accept": "application/json, application/xml, text/html, */*",
                                                       # Smaller answers are kinder to the site and less likely to be cut off. A part of a file, or a file for the disk, is wanted as it is.
                                                       **({"Accept-Encoding": "gzip"} if hold and not headers else {}), **(headers or {})})
        with turn(p.netloc):
            try:
                r = _opener.open(request, timeout=timeout)
            except urllib.error.HTTPError as e:
                if e.code in (301, 302, 303, 307, 308) and e.headers.get("Location"):
                    url = ascii_address(urllib.parse.urljoin(url, e.headers["Location"]))
                    continue
                raise
            if hold:
                with r:
                    return use(r)
        with r:
            return use(r)
    raise OSError(f"{url} keeps sending us somewhere else")


BIG = 200 << 20  # an answer larger than this is an archive, not a page: held whole, each gigabyte of it would take several in memory


def _read(r):
    raw = r.read(BIG + 1)
    if len(raw) <= BIG and getattr(r, "length", 0):  # it said how long it was, and stopped short: Python hands over the half as if it were the whole
        raise http.client.IncompleteRead(raw, r.length)
    if raw[:2] == b"\x1f\x8b":  # some sites compress whether or not you ask
        packed, raw = raw, b""
        while packed[:2] == b"\x1f\x8b" and len(raw) <= BIG:  # a file can be several compressed parts end to end
            part = zlib.decompressobj(31)
            raw += part.decompress(packed, BIG + 1 - len(raw))
            packed = part.unused_data if part.eof else b"\x1f\x8b"
    if len(raw) > BIG:
        raise TooBig(f"{r.url} sends more than {BIG >> 20} MB in one answer, so it's a whole archive and not a page. Nothing was kept. "
                     "Ask for one of its parts (a month, a file), or save it to disk with web.download and read it a piece at a time.")
    return raw, r.headers.get_content_charset()


def _bytes(url, timeout=25):
    return _ask(url, _read, timeout)


def _raw(url, timeout=25):
    return _text(*_bytes(url, timeout), url)


# What browsers take these names to mean: the set that was really in use, which is wider than the one the name stands for.
WIDER = {"shift_jis": "cp932", "sjis": "cp932", "x-sjis": "cp932", "ms_kanji": "cp932", "windows-31j": "cp932", "x-euc-jp": "euc_jp", "gb2312": "gb18030", "gbk": "gb18030",
         "euc-kr": "cp949", "ks_c_5601-1987": "cp949", "iso-8859-1": "cp1252", "latin1": "cp1252", "us-ascii": "cp1252", "ascii": "cp1252"}
KANA = "".join(map(chr, range(0x3041, 0x3097)))
# The ways a page was written before UTF-8, each with characters no page in its language goes long without.
OLD = (("cp932", KANA), ("euc_jp", KANA), ("gbk", "的一是不了在人有我他这个们中来上大为和国地到以说时要就出会可也你对生能而子那得于着下自之年过发后作里"),
       ("big5", "的一是不了在人有我他這個們中來上大為和國地到以說時要就出會可也你對生能而子那得於著下自之年過發後作裡"), ("euc_kr", "이다는을의에가하고지한도로서기를은니어있아리대사자그나시"))


def _guess(raw):
    """A page that doesn't say how it's written and isn't UTF-8. Read it each way it could have been, and take the reading
    in which the most everyday characters of that language turn up; with none, what a browser assumes, which is Western European."""
    s = raw.decode("utf-8", "replace")
    if s.count("\ufffd") * 2 < sum(c > "\x7f" for c in s):
        return s  # UTF-8 with some broken characters: more of what isn't plain English came out whole than didn't
    best = (0.1, raw.decode("cp1252", "replace"))
    letters = re.findall(r"[^\W\d_]", re.sub(r"(?is)<(script|style)\b.*?</\1>|<[^>]*>", "", best[1]))
    if sum(c > "\x7f" for c in letters) > len(letters) / 2:  # hardly a letter without an accent: that's an alphabet of its own, or a language written in two bytes a character
        older = (("cp1251", "оеаинтсрвл"), ("koi8-r", "оеаинтсрвл"))
    else:
        older = ()
    for name, everyday in OLD + older:
        try:
            s = raw.decode(name)
        except UnicodeDecodeError:
            continue
        best = max(best, (sum(c in everyday for c in s) / (sum(c > "\x7f" for c in s) or 1), s))
    return best[1]


def _text(raw, kind, url):
    said = (kind or (re.search(rb'charset=["\']?([\w-]+)', raw[:3000]) or [b"", b""])[1].decode()).lower()
    said, s = WIDER.get(said, said), None
    try:
        codecs.lookup(said)
    except LookupError:
        said = ""  # it doesn't say, or says something nobody knows
    for name in filter(None, (said, "utf-8")):
        try:
            s = raw.decode(name)
            break
        except UnicodeDecodeError:
            pass
    if s is None:
        s = raw.decode(said, "replace") if said else _guess(raw)
    if len(s) < 20000 and CHALLENGE.search(s):  # a page that asks you to prove you're human, sent as if it were the real one
        raise Blocked(url)
    return s


def parse_robots(text):
    """Rules that apply to us: a group naming us if there is one, otherwise the '*' group."""
    groups, agents, in_rules = {}, [], False
    for line in text.splitlines():
        key, _, val = line.split("#")[0].partition(":")
        key, val = key.strip().lower(), val.strip()
        if key == "user-agent":
            if in_rules:
                agents, in_rules = [], False
            agents.append(val.lower())
            groups.setdefault(val.lower(), [])
        elif key in ("allow", "disallow"):
            in_rules = True
            for a in agents:
                if val:
                    groups[a].append((key == "allow", val))
    # A site that turns away the agents people send to read for them means us as well, whatever we call ourselves.
    kin = [r for name in ("claude-user", "chatgpt-user") for r in groups.get(name, []) if not r[0]]
    # "Allow: /" for everyone else would win a tie with "Disallow: /" for them, so it goes.
    own = [r for r in groups.get(TOKEN, groups.get("*", [])) if not (r[0] and (False, r[1]) in kin)]
    return own + kin


def permitted(rules, path):
    """Longest matching rule wins; allow wins a tie (the published robots.txt standard)."""
    best = (-1, True)
    for allow, pat in rules:
        pat = urllib.parse.quote(pat, safe=SAFE)  # as the address is asked for, so a site's no in its own language still counts
        rx = re.escape(pat.rstrip("$")).replace(r"\*", ".*") + ("$" if pat.endswith("$") else "")
        if re.match(rx, path):
            best = max(best, (len(pat), allow))
    return best[1]


def _rules(origin):
    if urllib.parse.urlsplit(origin).netloc in WELCOME:
        return []
    if origin not in _robots:
        try:
            with urllib.request.urlopen(urllib.request.Request(origin + "/robots.txt", headers={"User-Agent": AGENT}), timeout=15) as r:
                said = _text(*_read(r), origin)
            _robots[origin] = parse_robots(said)
            if m := re.search(r"(?ims)^user-agent:\s*\*\s*$(?:(?!^user-agent:).)*?^crawl-delay:\s*(\d+)", said):
                _slow[urllib.parse.urlsplit(origin).netloc] = min(int(m[1]), 30)
        except urllib.error.HTTPError as e:
            if e.code >= 500 or e.code == 429:
                # We can't know, so stay out for now. But it hasn't said no, and it isn't remembered as if it had: one bad moment once shut a whole archive for the night.
                raise Unsure(f"{origin} couldn't give its robots.txt just now (error {e.code}), so there's no telling whether it lets programs in. It hasn't refused: try again in a while") from None
            _robots[origin] = []  # a missing file means no rules
        except Blocked:
            _robots[origin] = [(False, "/")]
        except OSError as e:
            why = str(getattr(e, "reason", e))
            raise OSError(f"couldn't reach {origin} ({why})" + (". This Python can't check certificates: on a Mac, run 'Install Certificates.command' in Applications/Python, or use /usr/bin/python3" if "CERTIFICATE" in why else "")) from None
    return _robots[origin]


def get(url, tries=3, how=_raw, wait=25):
    for n in range(tries):
        try:
            return how(url, wait)
        except urllib.error.HTTPError as e:
            if e.code not in (429, 502, 503, 504) or n == tries - 1:
                raise
            later = e.headers.get("Retry-After", "")
            time.sleep(min(int(later) if later.isdigit() else 8 * (n + 1), 60))
        except OSError:
            if n == tries - 1:
                raise
            time.sleep(3)


def get_bytes(url):
    return get(url, how=lambda u, wait: _bytes(u, wait)[0], wait=120)


def get_json(url):
    return json.loads(get(url))


def piece(url, start, length):
    """Part of a very large file: `length` bytes from `start`, unpacked if that part is gzipped (as each page in a Common Crawl file is)."""
    return get(url, how=lambda u, wait: _ask(u, _read, wait, {"Range": f"bytes={start}-{start + length - 1}"})[0], wait=120)


def download(url, into, starting=lambda size: None):
    """Fetch a big file to disk, picking up where an interrupted fetch stopped."""
    if into.exists():
        return into
    into.parent.mkdir(parents=True, exist_ok=True)
    part = into.with_name(into.name + ".part")

    def save(r):
        more = r.status == 206
        starting(int(r.headers.get("Content-Length") or 0))
        with open(part, "ab" if more else "wb") as f:
            have = f.tell() if more else 0
            while chunk := r.read(1 << 20):
                f.write(chunk)
        return have + int(r.headers.get("Content-Length") or 0)
    for n in range(5):
        have = part.stat().st_size if part.exists() else 0
        try:
            whole = _ask(url, save, 90, {"Range": f"bytes={have}-"} if have else None, hold=False)
            if part.stat().st_size >= whole:
                return part.replace(into)
        except urllib.error.HTTPError as e:
            if e.code == 416:
                return part.replace(into)
            if e.code in (401, 403, 404) or n == 4:
                raise
        except OSError:
            if n == 4:
                raise
        time.sleep(3 * (n + 1))
    raise OSError(f"could not fetch all of {url}")


def copies_until(url):
    """How recent a copy in an archive we may read, as YYYYMMDD.

    An archive is for pages that have gone or changed. If a living site turns programs away, its old pages are still
    history, but reading a fresh copy would just be a way round its answer.
    """
    p = urllib.parse.urlsplit(url if "//" in url else "http://" + url)
    try:
        refuses = not permitted(_rules(f"{p.scheme}://{p.netloc}"), p.path or "/")
    except Unsure:
        refuses = True  # until it can say
    except (OSError, ValueError):
        return time.strftime("%Y%m%d")  # nobody answers there any more
    if not refuses:
        try:
            _raw(url if "//" in url else "http://" + url)
        except Blocked:
            refuses = True
        except urllib.error.HTTPError as e:
            refuses = e.code in (401, 403, 429)
        except OSError:
            pass
    return time.strftime("%Y%m%d", time.gmtime(time.time() - (365 * 86400 if refuses else 0)))
