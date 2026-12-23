"""Mailing lists, Hacker News and Stack Exchange: each has a front door for programs."""
import calendar
import gzip
import html
import io
import json
import re
import time
import urllib.error
import urllib.parse as up
from pathlib import Path

from . import boards, library, usenet, web


FILES = r"(\.txt|\.txt\.gz|\.mbox|\.mbox\.gz|/\d{4}-\d\d)$"


def letters(raw):
    """Each message in a file of them: its headers and its body."""
    for part in re.split(rb"(?m)^From (?=\S+(?: at \S+)? .*\d{4}\s*$)", raw)[1:]:
        h, _, body = part.partition(b"\n")[2].replace(b"\r\n", b"\n").partition(b"\n\n")
        head = {}
        for line in re.sub(rb"\n[ \t]+", b" ", h).decode("latin-1").split("\n"):
            k, _, v = line.partition(":")
            head.setdefault(k.lower(), v.strip())
        yield head, body


def mailing_list(url, say=print, only=None):
    """A list whose archive page links to files of whole months: Mailman's pipermail, GNU's mbox folders and most others."""
    page = web.get(url)
    files = []
    for x in re.findall(r'href=["\']([^"\'#]+)["\']', page):
        u = up.urljoin(url, html.unescape(x))
        if re.search(FILES, u) and u not in files:
            files.append(u)
    if not files:
        return False
    p = up.urlsplit(url)
    a = library.Adder(p.netloc.replace("www.", "") + p.path.rstrip("/"), url)
    done = set(json.loads(a.resume() or "[]")) if (a.resume() or "").startswith("[") else set()
    say(f"{a.place}: {len(files)} files of messages")
    failed = []
    for i, u in enumerate(files, 1):
        if u in done:
            continue
        try:
            raw = web.get_bytes(u)
        except OSError:
            failed.append(u)
            continue
        for head, body in letters(raw):
            refs = re.findall(r"<[^>]+>", head.get("references", "") + " " + head.get("in-reply-to", ""))
            who = re.sub(r"\s*\(.*", "", head.get("from", ""))
            number = library.opaque(head.get("message-id") or f"{u}:{len(body)}:{body[:200]!r}")
            a.add(usenet.text(head, body), f"{u}#{number}", usenet.when(head), who, usenet.words(head.get("subject", "")), thread=a.place + ":" + (library.opaque(refs[0]) if refs else number),
                  parent=library.opaque(refs[-1] if refs else ""), key=number)
        done.add(u)
        a.state(json.dumps(sorted(done)))
        if i % 25 == 0:
            say(f"{a.place}: {i} of {len(files)} files, {a.seen:,} messages")
    # The files don't say each message's own address. What follows # tells messages apart here and means nothing to a browser.
    a.state("done", "links open the month's file a message is in, not the message itself" + (f"; {len(failed)} of {len(files)} files could not be read" if failed else ""))
    say(f"{a.place}: {a.seen:,} messages, {a.new:,} new to the library")
    return True


def hacker_news(words, say=print):
    """Every Hacker News story and comment with these words, 2006 to now."""
    a, end, last = library.Adder("news.ycombinator.com", "hn:"), int(time.time()), None
    while True:
        got = web.get_json("https://hn.algolia.com/api/v1/search_by_date?" + up.urlencode(dict(query=words, tags="(story,comment)", hitsPerPage=1000, numericFilters=f"created_at_i<={end}", typoTolerance="false")))["hits"]
        for x in got:
            a.add(boards.text(x.get("comment_text") or x.get("story_text") or x.get("url") or "", quotes=True), f"https://news.ycombinator.com/item?id={x['objectID']}", x["created_at"][:16].replace("T", " "),
                  x.get("author", ""), x.get("title") or x.get("story_title") or "", thread=f"hn:{x.get('story_id') or x['objectID']}")
        low = min([x["created_at_i"] for x in got], default=0)
        if len(got) < 1000 or low == last:
            break
        last = end = low
        say(f"Hacker News: {a.seen:,} so far, back to {time.strftime('%Y-%m-%d', time.gmtime(low))}")
    a.state("done", "only messages matching the words asked for, not whole conversations")
    say(f"Hacker News: {a.seen:,} messages with {words!r}, {a.new:,} new to the library")


class Gone(OSError):
    """Hacker News says it has no such item. A connection that failed hasn't said that."""


def hacker_news_thread(item_id, say=print):
    """Collect the complete conversation containing a Hacker News item ID."""
    if not re.fullmatch(r"\d+", str(item_id)):
        raise ValueError("a Hacker News conversation needs the numeric ID from an item link")

    base = "https://hacker-news.firebaseio.com/v0/item/{}.json"
    items = {}

    def fetch(number):
        number = int(number)
        if number not in items:
            item = web.get_json(base.format(number))
            if item is None:
                raise Gone(f"Hacker News item {number} is no longer available")
            items[number] = item
        return items[number]

    # A comment link can be the reporter's selected hit. Walk up to its story,
    # then collect every branch from that story, including unrelated replies.
    root = fetch(item_id)
    ancestors = set()
    while root.get("type") != "story" and root.get("parent"):
        if root["id"] in ancestors:
            raise ValueError("the reply chain leads back to itself")
        ancestors.add(root["id"])
        root = fetch(root["parent"])
    if root.get("type") != "story":
        raise ValueError(f"Hacker News item {item_id} does not belong to a story conversation")

    pending = [root["id"]]
    visited = set()
    missing = hidden = 0
    a = library.Adder("news.ycombinator.com", f"hn:thread:{root['id']}")
    title = root.get("title", "")
    link = "https://news.ycombinator.com/item?id={}"
    parents = []
    while pending:
        number = pending.pop()
        if number in visited:
            continue
        try:
            item = fetch(number)
        except OSError as e:
            if not isinstance(e, Gone) and getattr(e, "code", None) not in (404, 410):
                a.flush()  # keep what came, and leave the place unfinished: a dropped branch may be the correction
                raise
            missing += 1
            visited.add(number)
            continue
        visited.add(number)
        pending.extend(reversed(item.get("kids", [])))
        if item.get("deleted") or item.get("dead"):
            hidden += 1
            continue
        text = item.get("text") or item.get("url") or ""
        when = time.strftime("%Y-%m-%d %H:%M", time.gmtime(item.get("time", 0))) if item.get("time") else ""
        parent = link.format(item["parent"]) if item.get("parent") else ""
        url = link.format(item["id"])
        if parent:
            parents.append((parent, a.place, url))
        # Search collection uses the URL as its default key, so expanding a hit
        # into its conversation must not add that same item twice.
        a.add(boards.text(text, quotes=True), url, when,
              item.get("by", ""), item.get("title") or ("Re: " + title if item.get("type") == "comment" else title),
              thread=f"hn:{root['id']}", parent=parent)
    # A search hit may already be here without its parent. The parent must resolve to a post key.
    a.flush()
    a.db.executemany("update posts set parent=? where place=? and key=? and parent=''", parents)
    expected = root.get("descendants")
    note = f"selected HN discussions and search hits only. Last thread {root['id']}: {a.seen:,} readable items"
    if expected is not None:
        note += f", story lists {expected:,} comments"
    if hidden:
        note += f", skipped {hidden} deleted or hidden items"
    if missing:
        note += f"; {missing} linked items were unavailable from the API"
    a.state("done", note)
    say(f"Hacker News: {a.new:,} new to the library. {note}")


def stack_exchange(site, words, say=print):
    """Questions with these words on one Stack Exchange site, and every answer to them."""
    a, api = library.Adder(f"{site}.stackexchange.com", f"stackexchange:{site}"), "https://api.stackexchange.com/2.3"
    day = lambda t: time.strftime("%Y-%m-%d %H:%M", time.gmtime(t))
    for n in range(1, 11):
        got = web.get_json(f"{api}/search/advanced?" + up.urlencode(dict(q=words, site=site, pagesize=100, page=n, filter="withbody")))
        for q in got["items"]:
            a.add(boards.text(q["body"], quotes=True), q["link"], day(q["creation_date"]), str(q["owner"].get("user_id", "")), html.unescape(q["title"]), thread=q["link"])
        ids = {q["question_id"]: q for q in got["items"]}
        page = 1
        while ids:
            ans = web.get_json(f"{api}/questions/{';'.join(map(str, ids))}/answers?" + up.urlencode(dict(site=site, pagesize=100, page=page, filter="withbody")))
            for x in ans["items"]:
                q = ids[x["question_id"]]
                a.add(boards.text(x["body"], quotes=True), re.sub(r"/questions/.*", f"/a/{x['answer_id']}", q["link"]), day(x["creation_date"]), str(x["owner"].get("user_id", "")), "Re: " + html.unescape(q["title"]), thread=q["link"])
            if not ans.get("has_more"):
                break
            page += 1
        if not got.get("has_more"):
            break
    a.state("done", "only questions matching the words asked for, with their answers")
    say(f"{a.place}: {a.seen:,} messages, {a.new:,} new to the library")


def add_file(path, name, say=print):
    """Messages some other program collected: one JSON object a line, with at least `body` and `url`."""
    a = library.Adder(name, str(path))
    for i, line in enumerate(Path(path).read_text("utf-8", "replace").splitlines(), 1):
        if not line.strip():
            continue
        try:
            x = json.loads(line)
            # Several passages can come from one address, so what tells two lines apart is the address and the words together.
            a.add(x["body"], x["url"], x.get("date", ""), x.get("author", ""), x.get("title", ""), x.get("thread", ""), x.get("parent", ""),
                  x.get("key") or f"{x['url']}#{library.opaque(x['body'])}")
        except (ValueError, KeyError, TypeError) as e:
            raise SystemExit(f"line {i} of {path} isn't a message ({type(e).__name__}: {e}). Each line needs a JSON object with body and url; date (YYYY-MM-DD HH:MM), author, title and thread if there are any.")
    a.state("done")
    say(f"{name}: {a.seen:,} messages, {a.new:,} new to the library")
