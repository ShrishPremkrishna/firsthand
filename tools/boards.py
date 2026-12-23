"""Message boards, living and dead. Works out how a page is built rather than keeping a list of sites.

A section or a thread is walked by following its own "next page" links. Living boards are read slowly and only where
their robots.txt allows. Dead ones are read from the Internet Archive's copies.
"""
import datetime
import html
import json
import re
import time
import urllib.error
import urllib.parse as up
from concurrent.futures import ThreadPoolExecutor

from . import library, web

BLOCKS = r"p|div|li|h\d|pre|tr|section|article|blockquote|aside|td"
# How months begin in the languages boards were kept in: English, German, French, Spanish, Italian, Portuguese, Dutch, Polish, Russian.
MONTHS = {name: n for n, names in enumerate("""jan ene gen sty янв, feb fév fev lut фев, mar mär mrz maa мар, apr avr abr kwi апр, may mai mag maj mei май мая, jun juin giu cze июн,
    jul juil lug lip июл, aug aoû aou ago sie авг, sep set wrz сен, oct okt ott out paź окт, nov lis ноя, dec déc dez dic gru дек""".split(","), 1) for name in names.split()}


def block(h, start, tag):
    """The whole element of type `tag` that opens at `start`, counting nested ones."""
    depth = 0
    for m in re.compile(rf"<(/?){tag}\b", re.I).finditer(h, start):
        depth += -1 if m[1] else 1
        if not depth:
            return h[start:m.start()]
    return h[start:]


def text(h, quotes=False):
    """HTML to plain text. What someone quoted from another person is marked with ">", or left out."""
    h = re.sub(r"(?is)<(script|style|noscript)\b.*?</\1>", "", h or "")
    h = re.sub(r'(?i)<div([^>]*class="[^"]*(?:quotecontent|bbcode_quote|bbc_standard_quote|quote_container)[^"]*")', r"<blockquote\1", h)
    h = re.sub(r"(?s)<!--\s*QuoteBegin.*?<!--\s*QuoteEBegin\s*-->(.*?)<!--\s*QuoteEnd\s*-->.*?<!--\s*QuoteEEnd\s*-->", r"<blockquote>\1</blockquote>", h)  # older Invision
    h = re.sub(r"(?is)<blockquote>(?:\s*<font[^>]*>)?\s*(?:<[^>]+>)?quote:(?:</[^>]+>)?\s*<hr[^>]*>(.*?)<hr[^>]*>(?:\s*</font>)?\s*</blockquote>", r"<blockquote>\1</blockquote>", h)  # UBB
    # Older vBulletin: the word Quote: and then a table or a panel.
    while m := re.search(r'(?i)Quote:(?:\s*</(?:label|b|strong|div|span)>)*\s*<(table|div)\b[^>]*>', h):
        whole = block(h, m.start(1) - 1, m[1])
        h = h[:m.start()] + "<blockquote>" + whole[whole.index(">") + 1:] + "</blockquote>" + re.sub(rf"(?i)^</{m[1]}\s*>", "", h[m.start(1) - 1 + len(whole):])
    # The line a board puts at the top of a quotation to say whose it was: up to the end of that line, or failing that the end of the name.
    for end in (r"(?=<br\b|</(?:div|td|p|li|blockquote)>)", r"</(?:strong|b|i|em|span)>"):
        h = re.sub(r"(?is)(<blockquote[^>]*>(?:\s*<[^>]+>)*\s*)Originally Posted by.{0,200}?" + end, r"\1", h)
    while m := re.search(r"(?i)<(blockquote|aside)\b[^>]*>", h):
        whole = block(h, m.start(), m[1])
        inner = text(whole[len(m[0]):], quotes)
        said = "\n" + "\n".join("> " + l for l in inner.split("\n")) + "\n" if quotes and inner else "\n"
        h = h[:m.start()] + html.escape(said) .replace("\n", "<br>") + re.sub(rf"(?i)^</{m[1]}\s*>", "", h[m.start() + len(whole):])
    h = re.sub(rf"(?i)<br\s*/?>|</?({BLOCKS})\b[^>]*>", "\n", h)
    h = re.sub(r"[^\S\n]+", " ", html.unescape(re.sub(r"<[^>]+>", "", h)))
    return re.sub(r"\n{3,}", "\n\n", re.sub(r" ?\n ?", "\n", h)).strip()


def when(s, day_first=None):
    """The first date in a scrap of a page, or "" when it can't be told (03/04/2009 could be either way round)."""
    s = html.unescape(s)
    if m := re.search(r'data-time(?:stamp)?="(\d{9,10})"', s):
        return time.strftime("%Y-%m-%d %H:%M", time.gmtime(int(m[1])))
    if m := re.search(r'(?:datetime|content|title)="(\d{4}-\d\d-\d\d)T(\d\d:\d\d)(?::\d\d(?:\.\d+)?)?([+-]\d\d):?(\d\d)?', s):
        # The board gave its own clock and how far that is from UTC.
        local = datetime.datetime.fromisoformat(f"{m[1]} {m[2]}") - datetime.timedelta(hours=int(m[3]), minutes=int(m[3][0] + (m[4] or "0")))
        return local.strftime("%Y-%m-%d %H:%M")
    if m := re.search(r'(?:datetime|content|title)="(\d{4}-\d\d-\d\d)T(\d\d:\d\d)', s):
        return f"{m[1]} {m[2]}"
    if m := re.search(r"new Date\(((?:19[89]|20\d)\d), ?(\d\d?), ?(\d\d?)", s):  # written by a script, which counts months from nought
        return f"{m[1]}-{int(m[2]) + 1:02}-{int(m[3]):02}"
    t = re.sub(r"<[^>]+>", " ", re.sub(r"(?i)</?sup>", "", s))
    today = datetime.date.today()
    if m := re.search(r"\b(today|yesterday)\b[ ,at]*\d", t, re.I):
        return (today - datetime.timedelta(m[1].lower() == "yesterday")).isoformat()
    if m := re.search(r"\b(20\d\d|19[89]\d)-(\d\d)-(\d\d)\b", t):
        return m[0]
    mon = "(" + "|".join(sorted(MONTHS, key=len, reverse=True)) + r")[^\W\d_]*\.?"
    if m := re.search(rf"\b{mon}\s+(\d\d?)(?:st|nd|rd|th)?,?\s+((?:19[89]\d|20\d\d))", t, re.I):
        return f"{m[3]}-{MONTHS[m[1].lower()]:02}-{int(m[2]):02}"
    if m := re.search(rf"\b(\d\d?)(?:st|nd|rd|th|\.)?\s+(?:de\s+)?{mon},?\s+(?:de\s+)?((?:19[89]\d|20\d\d))", t, re.I):
        return f"{m[3]}-{MONTHS[m[2].lower()]:02}-{int(m[1]):02}"
    if m := re.search(r"\b(\d\d?)[-/.](\d\d?)[-/.]((?:19[89]\d|20\d\d))", t):
        a, b = int(m[1]), int(m[2])
        if a > 12 or b > 12 or a == b:
            return f"{m[3]}-{b if a > 12 else a:02}-{a if a > 12 else b:02}"
        if re.search(r"\d\.\d\d?\.", m[0]):  # with full stops, the day comes first everywhere it's written that way
            day_first = True
        if day_first is not None:
            return f"{m[3]}-{b if day_first else a:02}-{a if day_first else b:02}"
        return f"{m[3]}"
    if m := re.search(r"(?<![\d/])(\d\d?)/(\d\d?)/(\d\d)(?![\d/])", t):  # 7/23/00: only with slashes, since 1.2.11 is as likely a version of something
        return when(f"{m[1]}/{m[2]}/{'19' if int(m[3]) > 80 else '20'}{m[3]}", day_first)
    return ""


def day_first(h):
    """Whether a page writes 25/12/2009 or 12/25/2009, if any date on it gives that away."""
    slashed = r"(?<![\d/])(\d\d?)/(\d\d?)/\d\d(?![\d/])"
    for a, b in re.findall(r"\b(\d\d?)[-/.](\d\d?)[-/.](?:19[89]\d|20\d\d)", h) + re.findall(slashed, h):
        if (int(a) > 12) != (int(b) > 12):
            return int(a) > 12


# How each kind of board marks one message: (where it starts, which element holds the words)
KINDS = [
    ("XenForo", r'<article[^>]*data-content="post-(\d+)"[^>]*>', r'<div class="bbWrapper">', "#post-{}"),
    ("phpBB", r'<div id="p(\d+)" class="[^"]*\bpost\b[^"]*"[^>]*>', r'<div class="content">', "#p{}"),
    ("PunBB", r'<div id="p(\d+)" class="[^"]*\bblockpost\b[^"]*"[^>]*>', r'<div class="postmsg">', "#p{}"),
    ("vBulletin", r'<(?:table|div|li)[^>]*id="post_?(\d+)"[^>]*>', r'<(?:div|blockquote)[^>]*(?:id="post_message_\d+"|class="[^"]*postcontent[^"]*")[^>]*>', "#post{}"),
    ("SMF", r'<div class="post_wrapper">|<div[^>]*class="[^"]*\bpost_container\b[^"]*"[^>]*>', r'<div[^>]*class="[^"]*\binner\b[^"]*"[^>]*>', "#msg{}"),
    ("Invision", r'<article[^>]*id=[\'"]elComment_(\d+)[\'"][^>]*>', r'<div[^>]*data-role=[\'"]commentContent[\'"][^>]*>', "#findComment-{}"),
    ("old Invision", r'<!--\s*Begin Msg Number (\d+)\s*-->|<div[^>]*id=[\'"]post_id_(\d+)[\'"][^>]*>', r'<(?:div|span)[^>]*(?:class|id)=[\'"](?:postcolor|post entry-content)\b[^\'"]*[\'"][^>]*>', "#entry{}"),
    ("vBulletin 2", r'<a name="post(\d+)"></a>', r'(?is)<td[^>]*width="100%"[^>]*>.*?<p>\s*(?P<words><font[^>]*>)', "#post{}"),
    ("UBB", r'<a name="(\d{6})"></a>', r'(?i)<hr[^>]*>\s*(?P<words><font[^>]*>)', "#{}"),
    ("old phpBB", r'<a name="(\d+)"></a>', r'<(?:span|div) class="postbody">', "#{}"),
]
TAGS = r"(?:\s*<[^>]+>)*\s*([^<]{1,60}?)\s*<"
AUTHOR = [r'(?i)<a name="(?:post\d+|\d{6})"></a>' + TAGS, r"(?:class|id)=['\"](?:normalname|unreg|author vcard)['\"][^>]*>" + TAGS, r'data-author="([^"]+)"', r"class=['\"][^'\"]*cAuthorPane_author[^'\"]*['\"][^>]*>" + TAGS, r"class=['\"][^'\"]*(?:username|bigusername)[^'\"]*['\"][^>]*>" + TAGS,
          r'<b class="postauthor"[^>]*>([^<]+)<', r'title="View the profile of ([^"]+)"', r"class=['\"](?:name|poster|author)['\"][^>]*>" + TAGS, r'<div class="postleft">\s*<dl>\s*<dt>' + TAGS]


def messages(h, url):
    """Every message on a page: (number, author, date, words, link). Nothing, if the page is built some way we don't know."""
    order = day_first(h)
    for kind, start, words, anchor in KINDS:
        at = list(re.finditer(start, h))
        got = []
        for i, m in enumerate(at):
            piece = h[m.start():at[i + 1].start() if i + 1 < len(at) else len(h)]
            w = re.search(words, piece)
            num = next(filter(None, m.groups()), "") if m.groups() else (re.search(r'id="msg_(\d+)"', piece) or ["", ""])[1]
            if not w or not num:
                continue
            opens = w.start("words") if "words" in w.groupdict() else w.start()
            body = block(piece, opens, re.match(r"<(\w+)", piece[opens:])[1])
            head = piece[:opens]
            name = next((x[1] for rx in AUTHOR for x in [re.search(rx, piece)] if x), "")
            got.append((num, html.unescape(name).strip(), when(head, order) or when(piece[opens + len(body):], order), text(re.sub(r"^<[^>]+>", "", body), quotes=True), url.split("#")[0] + anchor.format(num)))
            if kind == "UBB":  # it numbers the messages of each conversation from nought
                got[-1] = (f"{conversation(url)}#{num}", *got[-1][1:])
        if got:
            return kind, got
    return unnumbered(h, url, order)


def unnumbered(h, url, order):
    """Boards from before messages had numbers on the page. Their place in the conversation is their number."""
    here, got = conversation(url), []
    # WWWBoard, everywhere from 1996: one message to a page, with what it answers named at the top.
    if m := re.search(r"(?i)Posted by:? (.{1,300}?) on (\w+ \d\d?, \d{4}|\d\d?/\d\d?/\d\d(?:\d\d)?)[^<]{0,20}(.*)", re.sub(r"\s+", " ", h)):
        words = re.sub(r"(?is)^\s*(?:</?[pb]>\s*)*In Reply to:.*?(?=<p|<br|<hr)", "", m[3])
        words = re.split(r"(?is)<hr|<a name=\"followups\"|<!-- #EndEditable|<center>\s*\[|Follow Ups:|<ul>\s*<li>\s*<a href=\"?[^>]*\d\.html?\"?>", words)[0]
        return "WWWBoard", [(re.search(r"(\d+)\.html?$", here)[1] if re.search(r"/\d+\.html?$", here) else here, text(m[1]), when(m[2], order), re.sub(r"(?m)^: ?", "> ", text(words, quotes=True)), url)]
    # YaBB, and the first SMF: only the page made for printing holds a whole conversation, and it's what was mostly saved.
    for m in re.finditer(r"(?is)Title:\s*<b>.{0,300}?</b>\s*<br\s*/?>\s*Post by:?\s*<b>(.{0,200}?)</b>\s*on\s*<b>(.{0,60}?)</b>.*?<hr[^>]*>(.*?)(?=<hr|</td>\s*</tr>\s*(?:<tr|</table>\s*<br|</table>\s*</body))", h):
        got.append((f"{here}#{len(got)}", text(m[1]), when(m[2], order), text(m[3], quotes=True), url))
    if got:
        return "YaBB", got
    # ezboard, a million small boards from 1999: a row for each message, the writer on the left.
    for row in re.split(r"(?i)(?=<tr\b[^>]*>\s*<td[^>]*>(?:\s*<(?!/?t[dr])[^>]+>)*\s*<a href=[^>]*showPublicProfile)", h)[1:]:
        if m := re.search(r"(?is)showPublicProfile[^>]*>(.*?)</a>.*?(\d\d?/\d\d?/\d\d).*?<hr[^>]*>(.*?)</td>", row):
            got.append((f"{here}#{number(url)}.{len(got)}", text(m[1]), when(m[2], order), text(m[3], quotes=True), url))
    return ("ezboard" if got else ""), got


THREAD = re.compile(r"/threads/[^/]+|viewtopic[./]|showthread\.php|-t\d+(?:-\d+)?\.html|[?;&](?:show)?topic=\d+|act=ST\b.*[?;&]t=\d+|/topic/\d+|/topic,\d+|YaBB\.\w+\?.*num=\d|showMessage\?topicID=\d|/messages/\d+\.html?$", re.I)


NOISE = "sid s phpsessid highlight hilit view goto sort order pp mode topicdays postdays postorder st sk sd".split()


def tidy(u):
    """One address per page, whatever a board adds to its links."""
    p = up.urlsplit(re.sub(r"__p__\d+|(?<=[?&;])pid=\d+[&;]?(?=.*showtopic=)|(showtopic=\d+.*)[&;]pid=\d+", r"\1", html.unescape(u)))  # which message was linked to: the same page over again
    q = [(k, v) for k, v in up.parse_qsl(p.query.replace(";", "&"), keep_blank_values=True) if k.lower() not in NOISE and (k != "daysprune" or v == "-1") and not (k == "index" and "showMessage" in u)
         or k == "st" and v != "0" and re.search(r"showtopic=|act=ST\b", p.query)]  # on Invision boards that's the page
    return up.urlunsplit((p.scheme, p.netloc, p.path, up.urlencode(q, safe="/.,-"), ""))


def next_page(h, url):
    for m in re.finditer(r"<(?:a|link)\b[^>]*>", h):
        if re.search(r'\brel=["\'][^"\']*\bnext\b|class=["\'][^"\']*(?:pageNav-jump--next|\bnext\b)', m[0]) and (x := re.search(r'href=["\']([^"\']+)', m[0])):
            u = tidy(up.urljoin(url, x[1]))
            # Some boards use rel=next for the next conversation. Only another page of this one counts.
            if u != tidy(url) and stem(u) == stem(url):
                return u
    # Otherwise the lowest page number above this one.
    more = {}
    for x in re.findall(r'href=["\']([^"\']+)', h):
        try:
            u = tidy(up.urljoin(url, html.unescape(x)))
        except ValueError:
            continue
        if number(u) > number(url) and stem(u) == stem(url):
            more[number(u)] = u
        elif m := re.fullmatch(re.escape(re.sub(r"(?<=/)\d+/$", "", tidy(url))) + r"(\d+)/", u):  # …/repair/40/
            if int(m[1]) > int((re.search(r"(?<=/)(\d+)/$", tidy(url)) or [0, 0])[1]):
                more[int(m[1])] = u
    return more[min(more)] if more else None


def number(u):
    """Which page of a section or conversation an address is."""
    m = re.search(r"viewtopic\.php\?id=\d+&p=(\d+)|[?&;](?:page|start|st|pagenumber)=(\d+)|/page(?:-?|__st__)(\d+)|/index(\d+)|-t\d+-(\d+)\.html|topic[=,]\d+\.(\d+)", u)
    return int(next(x for x in m.groups() if x)) if m else 0


def conversation(u):
    """A conversation's address without its page number."""
    return re.sub(r"[&?;]?\b(start|page|st|pagenumber)=\d+|/page(?:-?|__st__)\d+|(?<=[?&;])p=\d+$|(/topic/\d+/\d+)/\d+(?=\.html)", r"\2", u)


def stem(u):
    p = up.urlsplit(tidy(u))
    q = [(k, re.sub(r"\.\d+$", "", v)) for k, v in up.parse_qsl(p.query) if k not in ("page", "start", "st", "pagenumber", "daysprune") and not (k == "p" and "viewtopic.php?id=" in u)]  # on PunBB, p is the page
    return p.netloc, re.sub(r"(/page(?:-?|__st__)\d+|/index\d+|-\d+(?=\.html$)|\.\d+(?=\.html$))", "", p.path).rstrip("/").replace("/index.html", ""), tuple(q)


def threads_on(h, url):
    """Conversations listed on a section's page: address and title."""
    found = {}
    for m in re.finditer(r'(?s)<a\b[^>]*href=["\']([^"\']+)["\'][^>]*>(.*?)</a>', h):
        try:
            u = up.urljoin(url, html.unescape(m[1]))
        except ValueError:
            continue
        if up.urlsplit(u).netloc != up.urlsplit(url).netloc or not THREAD.search(u) or re.search(r"[?&;](p|do|action)=|lastpost|/latest|/unread|/post-|#", u.replace("#new", "")):
            continue
        u, t = tidy(u), text(m[2])
        u = re.sub(r"(/threads/[^/]+).*", r"\1/", u)
        if len(t) > len(found.get(u, "")):
            found[u] = t
    for x, t in re.findall(r'(?s)<span[^>]*id="msg_\d+"[^>]*>\s*<a href="([^"]+)"[^>]*>(.*?)</a>', h):  # SMF boards can have addresses that say nothing
        found.setdefault(tidy(up.urljoin(url, x)), text(t))
    # Page numbers beside a title are links too: keep the shortest address of each conversation.
    best = {}
    for u, t in found.items():
        s = stem(u)
        if s not in best or len(u) < len(best[s][0]):
            best[s] = (u, max(t, best.get(s, ("", ""))[1], key=len))
    return [(u, t) for u, t in best.values() if not re.fullmatch(r"[\d\s»«<>…]*", t)]


def how_many(h):
    """How many conversations a section says it has, if it says."""
    m = re.search(r"threads \d[\d,]* to \d[\d,]* of (\d[\d,]*)", h, re.I) or re.search(r">\s*(\d[\d,]*) topics\b", h, re.I)
    return int(m[1].replace(",", "")) if m else 0


def sections_on(h, url):
    """The sections a board's front page lists."""
    found = {}
    for m in re.finditer(r'(?s)<a\b[^>]*href=["\']([^"\']+)["\'][^>]*>(.*?)</a>', h):
        u, t = tidy(up.urljoin(url, html.unescape(m[1]))), text(m[2])
        if up.urlsplit(u).netloc == up.urlsplit(url).netloc and 2 < len(t) < 80 and re.search(r"viewforum|forumdisplay|/forums/[^/]+\.\d+/?$|board[=,]\d|/forum/\d+|-f\d+/?$|/c/[^/]+/", u):
            found.setdefault(u, t)
    return list(found.items())[:80]


def title_of(h):
    m = re.search(r'(?is)<meta[^>]*property="og:title"[^>]*content="([^"]+)"', h) or re.search(r"(?is)<title[^>]*>(.*?)</title>", h)
    return text(m[1]) if m else ""


def add_thread(a, url, title="", fetch=web.get, limit=400):
    """Every page of one conversation. Returns how many messages it had."""
    first, n, seen = url, 0, set()
    for _ in range(limit):
        h = fetch(url)
        kind, got = messages(h, url)
        title = title or title_of(h)
        fresh = [g for g in got if g[0] not in seen]
        for num, who, date, body, link in fresh:
            a.add(body, link, date, who, ("Re: " if seen else "") + title, thread=first, key=f"{up.urlsplit(first).netloc}:{kind}:{num}")
            seen.add(num)
        n += len(fresh)
        url = next_page(h, url)
        if not url or not fresh:
            break
    return n


def discourse_topic(a, root, topic):
    t = web.get_json(f"{root}/t/{topic}.json")
    got, ids = t["post_stream"]["posts"], t["post_stream"].get("stream", [])
    for i in range(len(got), len(ids), 20):
        got += web.get_json(f"{root}/t/{topic}/posts.json?" + "&".join(f"post_ids[]={x}" for x in ids[i:i + 20]))["post_stream"]["posts"]
    for p in got:
        a.add(text(p.get("cooked"), quotes=True), f"{root}/t/{topic}/{p['post_number']}", p["created_at"][:16].replace("T", " "), p.get("username", ""),
              ("Re: " if p["post_number"] > 1 else "") + t["title"], thread=f"{root}/t/{topic}", key=f"{root}#{p['id']}")
    return len(got)


def discourse(url, root, say, only=None):
    """A Discourse board: one conversation, one category, or everything it has."""
    host, path = up.urlsplit(root).netloc.replace("www.", ""), up.urlsplit(url).path
    if m := re.match(r"/t/(?:[^/]+/)?(\d+)", path):
        a = library.Adder(host, root)
        n = discourse_topic(a, root, m[1])
        a.state("done", "only the conversations asked for")
        return say(f"{a.place}: one conversation of {n} messages, {a.new} new to the library")
    c = re.match(r"/c/(.+?)/?(\d+)?/?$", path)
    if not c and not only and path.strip("/"):
        raise SystemExit("give a category's address (/c/…), a conversation's (/t/…), or the front page for the whole board")
    if c or only:
        a = library.Adder(host + (path.rstrip("/") if c else ""), url)
        s = progress(a)
        if s.get("only") != only or not s:
            s = {"page": 0, "todo": [], "only": only, "done": 0, "failed": 0}
        while s["page"] is not None:
            got = web.get_json(f"{root}{path.rstrip('/') if c else '/latest'}.json?page={s['page']}")["topic_list"]
            have = {t[0] for t in s["todo"]}
            s["todo"] += [[t["id"], t["title"]] for t in got["topics"] if t["id"] not in have and (not only or re.search(only, t["title"], re.I))]
            s["page"] = s["page"] + 1 if got.get("more_topics_url") and got["topics"] else None
            a.state(json.dumps(s))
            if s["page"] and s["page"] % 50 == 0:
                say(f"{a.place}: looked through {s['page']} pages of titles, {len(s['todo']):,} conversations to read so far")
        say(f"{a.place}: {len(s['todo']):,} conversations to read, at least {len(s['todo']) * web.GAP / 60:.0f} minutes")
        while s["todo"]:
            try:
                discourse_topic(a, root, s["todo"][0][0])
            except (urllib.error.HTTPError, web.Blocked):
                s["failed"] = s.get("failed", 0) + 1
            s["todo"].pop(0)
            s["done"] = s.get("done", 0) + 1
            a.state(json.dumps(s))
            if len(s["todo"]) % 100 == 0:
                say(f"{a.place}: {len(s['todo']):,} conversations to go, {a.seen:,} messages")
        lost = f"{s['failed']} of {s['done']} conversations could not be read" if s.get("failed") else ""
        a.state("done", "; ".join(n for n in (f"only conversations whose titles match {only!r}" if only else "", lost) if n))
        return say(f"{a.place}: {a.seen:,} messages, {a.new:,} new to the library" + (f"; {lost}" if lost else ""))
    # The front page: every public message, newest first, fifty at a time.
    a = library.Adder(host, root)
    before = progress(a).get("before")
    say(f"{a.place}: collecting the whole board. Give a category's address to collect one part")
    while True:
        got = web.get_json(f"{root}/posts.json" + (f"?before={before}" if before else "")).get("latest_posts", [])
        for p in got:
            a.add(text(p.get("cooked"), quotes=True), f"{root}/t/{p['topic_id']}/{p['post_number']}", p["created_at"][:16].replace("T", " "), p.get("username", ""),
                  ("Re: " if p["post_number"] > 1 else "") + p.get("topic_title", ""), thread=f"{root}/t/{p['topic_id']}", key=f"{root}#{p['id']}")
        # Numbers with nothing public behind them come back empty, so step down past them.
        before = min([p["id"] for p in got]) if got else (before or 0) - 50
        a.state(json.dumps({"before": before}))
        if a.seen % 1000 < 50:
            say(f"{a.place}: {a.seen:,} messages so far")
        if before <= 1:
            break
    a.state("done")
    say(f"{a.place}: {a.seen:,} messages, {a.new:,} new to the library")


def progress(a):
    """How far an unfinished walk got. A finished one starts again, and picks up only what's new."""
    s = a.resume() or ""
    return json.loads(s) if s.startswith("{") else {}


def get(url, say=print, only=None):
    p = up.urlsplit(url)
    root = f"{p.scheme}://{p.netloc}"
    h = web.get(url)
    if re.search(r'<meta name="generator" content="Discourse', h):
        return discourse(url, root, say, only)
    if m := re.search(r'<link[^>]*rel="canonical"[^>]*href="([^"]+)"|<link[^>]*href="([^"]+)"[^>]*rel="canonical"', h):
        own = up.urljoin(url, html.unescape(m[1] or m[2]))  # the board's own name for this page, which its page numbers are built on
        url = own if up.urlsplit(own).netloc == p.netloc else url
    kind, got = messages(h, url)
    if got:  # it's one conversation
        a = library.Adder(p.netloc.replace("www.", ""), root)
        n = add_thread(a, tidy(url))
        a.state("done", "only the conversations asked for")
        return say(f"{a.place}: one conversation of {n} messages, {a.new} new to the library")
    if re.search(r"vbulletin", h, re.I) and "daysprune" not in url:
        url += ("&" if "?" in url else "?") + "daysprune=-1"  # otherwise it lists only the last month's conversations, and doesn't say so
        h = web.get(url)
    if re.search(r"thread|topic|[?&](tid|mid|t)=\d", url, re.I) and not next_page(h, url):
        raise SystemExit("that looks like one conversation, on a board built in a way this doesn't know. `./firsthand page URL` will read it; to collect it, see 'When nothing here fits' in PLACES.md.")
    inside = sections_on(h, url)
    listed = len(threads_on(h, url))
    if inside and (not listed or len(inside) > listed and not next_page(h, url)):
        raise SystemExit("that's a list of sections. Give the address of one, or several:\n" + "\n".join(f"  {t[:60]}  {u}" for u, t in inside))
    query = "&".join(f"{k}={v}" for k, v in stem(url)[2])
    a = library.Adder(p.netloc.replace("www.", "") + (stem(url)[1] or "") + ("?" + query if query else ""), url)
    s = progress(a) or {"list": tidy(url), "todo": [], "done": 0, "empty": 0}
    if s.get("only") != only:
        s = {"list": tidy(url), "todo": [], "done": 0, "empty": 0, "only": only}
    listed, has = 0, how_many(h)
    while s["list"]:
        page = web.get(s["list"])
        have = {t[0] for t in s["todo"]}
        s["todo"] += [t for t in threads_on(page, s["list"]) if t[0] not in have and (not only or re.search(only, t[1], re.I))]
        s["list"] = next_page(page, s["list"])
        a.state(json.dumps(s))
        listed += 1
        if listed % 50 == 0:
            say(f"{a.place}: looked through {listed} pages of titles, {len(s['todo']):,} conversations to read so far")
    if only and listed and not s["todo"] and not s["done"]:
        raise SystemExit(f"none of the titles on {listed} pages match {only!r}")
    if not s["todo"] and not s["done"]:
        raise SystemExit(f"no conversations found at {url}. It may need an account, or be built in a way this doesn't know. See 'When nothing here fits' in PLACES.md.")
    if has and not only and listed and len(s["todo"]) < has * .8:
        a.state(note=f"the board says this section has {has:,} conversations, but only {len(s['todo']):,} could be listed")
        say(f"{a.place}: the board says there are {has:,} conversations here, but only {len(s['todo']):,} could be listed")
    say(f"{a.place}: {len(s['todo']):,} conversations to read, at least {len(s['todo']) * web.GAP / 60:.0f} minutes")
    while s["todo"]:
        u, t = s["todo"][0]
        try:
            n = add_thread(a, u, t)
            s["empty"] += not n
        except (urllib.error.HTTPError, web.Blocked):
            s["empty"] += 1
        s["todo"].pop(0)
        s["done"] += 1
        if s["done"] == 8 and s["empty"] == 8:
            raise SystemExit(f"{a.place}: the first eight conversations came back with no messages, so this board is built in a way this doesn't know, or needs an account.")
        if s["done"] % 10 == 0 or not s["todo"]:
            a.state(json.dumps(s))
        if s["done"] % 100 == 0:
            say(f"{a.place}: {s['done']:,} conversations read, {len(s['todo']):,} to go, {a.seen:,} messages")
    old = a.db.execute("select note from places where place = ?", (a.place,)).fetchone()[0] or ""
    notes = [old if old.startswith("the board says") else "", f"only conversations whose titles match {only!r}" if only else "", f"{s['empty']} of {s['done']} conversations could not be read" if s["empty"] else ""]
    a.state("done", "; ".join(n for n in notes if n))
    say(f"{a.place}: {a.seen:,} messages, {a.new:,} new to the library" + (f"; {s['empty']} of {s['done']} conversations could not be read" if s["empty"] else ""))


def get_archived(url, say=print, only=None):
    """A board that has gone, from the copies the Internet Archive made of its conversations."""
    until = web.copies_until(url)
    p = up.urlsplit(url if "//" in url else "http://" + url)
    a = library.Adder(p.netloc.replace("www.", "") + " (archived)", url)
    s = progress(a)
    if not s:
        rows, more = [], ""
        while more is not None:  # the Archive's list comes in pieces, each ending with where the next begins
            got = web.get("https://web.archive.org/cdx/search/cdx?" + up.urlencode(dict(url=p.netloc + p.path, matchType="prefix", fl="original,timestamp", collapse="urlkey", to=until, limit=50000, showResumeKey="true",
                                                                                       **({"resumeKey": more} if more else {}))) +
                          "&filter=statuscode:200&filter=original:.*(viewtopic|showthread|ubb=get_topic|/threads/|topic=|act=ST[^a-zA-Z]|/topic/[0-9]|topic,|-t[0-9]|YaBB.*num=[0-9]|showMessage.*topicID|/messages/[0-9]*[.]htm).*", tries=5, wait=180).splitlines()
            more = got.pop().strip() if len(got) > 1 and not got[-2].strip() else None
            rows += [r for r in got if r.strip()]
            if more:
                say(f"{a.place}: {len(rows):,} saved addresses listed so far")
        pages = {}
        for row in rows:
            u, stamp = row.rsplit(" ", 1)
            if re.search(r"[?&;](view|goto|mode|do|action)=|print|/post-|\.msg|\.rss", re.sub(r"action=print(?=(;|%3B|&)num=)", "", u)) or ("ubb=" not in u and "viewtopic.php?id=" not in u and re.search(r"[?&;]p=", u)) or (only and not re.search(only, u, re.I)):
                continue
            pages[tidy(u)] = stamp
        if not pages:
            a.db.execute("delete from places where place = ? and not exists (select 1 from posts where place = ?)", (a.place, a.place))
            a.db.commit()
            raise SystemExit(f"The Internet Archive has no conversations saved from {url}." if not rows else
                             f"The Internet Archive saved {len(rows):,} pages of conversations from {url}, and none has an address matching {only!r}. "
                             "With --archived, --only is matched against addresses: a title isn't known until its page has been read.")
        s = {"todo": sorted(pages.items(), key=lambda p: (p[1], p[0])), "done": 0, "empty": 0}  # what was saved first, first: on a big board that's the years nobody else has
        a.state(json.dumps(s))
    say(f"{a.place}: {len(s['todo']):,} saved pages to read, at least {len(s['todo']) * web.GAP / 60:.0f} minutes")

    def read(saved):
        copy = f"https://web.archive.org/web/{saved[1]}/{saved[0]}"
        try:
            h = web.get(copy.replace(saved[1], saved[1] + "id_", 1), wait=60)
            return (h, *messages(h, copy))
        except (OSError, web.Blocked):
            return "", "", []

    def answers():
        with ThreadPoolExecutor(web.AT_ONCE["web.archive.org"]) as several:
            while s["todo"]:
                some = s["todo"][:20]
                for saved, answer in zip(some, several.map(read, some)):
                    s["todo"].pop(0)
                    yield saved, answer

    for (u, stamp), (h, kind, got) in answers():
        title, thread = re.sub(r"\s*[-|•].{0,60}$", "", title_of(h)), conversation(u)
        if kind == "WWWBoard":  # a page is one message here, and its heading is all that says which conversation it's in
            title = text((re.search(r"(?is)<h1[^>]*>(.*?)</h1>", h) or ["", title])[1])
            thread = u.rsplit("/", 1)[0] + "/#" + re.sub(r"(?i)^(re: ?)+", "", title)
        elif kind == "YaBB":  # its pages are all called Print Page
            title = text(re.search(r"(?is)Title:\s*<b>(.*?)</b>", h)[1])
        for i, (num, who, date, body, link) in enumerate(got):
            a.add(body, link, date, who, ("Re: " if i or number(u) > 1 else "") + title, thread=thread, key=f"{p.netloc}:{kind}:{num if kind != 'WWWBoard' else u}")
        s["done"] += 1
        s["empty"] += not got
        if s["done"] == s["empty"] == 20:
            s.update(todo=[], done=0, empty=0)
            a.state("")
            raise SystemExit(f"{a.place}: the first twenty saved pages came back with no messages, so either the Internet Archive is struggling (try again in an hour) or this board is built in a way "
                             "this doesn't know. `./firsthand page` on one of its copies tells you which. For the second, see 'When nothing here fits' in PLACES.md.")
        if s["done"] % 20 == 0:
            a.state(json.dumps(s))
        if s["done"] % 100 == 0:
            say(f"{a.place}: {s['done']:,} pages read, {len(s['todo']):,} to go, {a.seen:,} messages")
    a.state("done", f"only what the Internet Archive saved; {s['empty']} of {s['done']} saved pages had no messages we could read")
    say(f"{a.place}: {a.seen:,} messages, {a.new:,} new to the library")
