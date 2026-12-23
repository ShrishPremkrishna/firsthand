"""Checks a story against what people actually wrote, and turns it into a page with those messages beside it.

A story is stories/NAME/story.md: ordinary Markdown, where each claim links to the message or page it rests on. `check`
keeps a copy of every message the story links to in stories/NAME/messages.json, so the story can be checked and read
without the library.
"""
import csv
import html
import json
import re
import webbrowser
from pathlib import Path

from . import library, pages, web
from . import print as printed

LINK = re.compile(r"\[((?:[^\[\]]|\[[^\]]*\])*)\]\(([^)\s]+)\)")
# Quotation marks as English, German, French and Japanese write them.
QUOTE = re.compile(r"“([^”]+)”|(?<![\w=])\"([^\"\n]+)\"(?!\w)|„([^“”]+)[“”]|«\s*([^»]+?)\s*»|「([^」]+)」|『([^』]+)』")
UNSPACED = re.compile(f"[{library.UNSPACED}]")


def folder(name):
    d = Path(name)
    return d if (d / "story.md").exists() else library.HERE / "stories" / name


def plain(s):
    s = s.translate(str.maketrans({"’": "'", "‘": "'", "“": '"', "”": '"', "–": "-", "—": "-", "\u00a0": " "}))
    s = re.sub(r"\s+", " ", re.sub(r"(?m)^\s*[>|]+\s?|[*_`]", "", s)).strip().lower()
    # Where a language is written without spaces, a line that breaks in the middle of a sentence hasn't put one there.
    return re.sub(f"(?<=[{library.UNSPACED}\u3000-\u303f\uff00-\uff65]) (?=[{library.UNSPACED}\u3000-\u303f\uff00-\uff65])", "", s)


def holds(quote, text):
    """Whether these words are there, in this order. An ellipsis or [a note] in a quotation may stand for words left out."""
    at, text = 0, plain(text)
    for part in re.split(r"…|\.\.\.|\[[^\]]*\]", quote):
        part = plain(part).strip(" .,;:!?")
        if part:
            at = text.find(part, at)
            if at < 0:
                return False
            at += len(part)
    return at > 0


def supports(message, quote):
    # A shared URL can hold distinct messages. No ellipsis can turn two speakers into one.
    return any(holds(quote, part) for part in [message["title"], *message.get("passages", [message["body"]])])


def paragraphs(md):
    return [p.strip() for p in re.split(r"\n\s*\n", re.sub(r"(?s)\A---\n.*?\n---\n", "", md)) if p.strip()]


def quotations(p):
    """Read what is quoted and which links could support it."""
    links, words, spans, at = [u for _, u in LINK.findall(p)], "", [], 0
    for m in LINK.finditer(p):  # the paragraph as it reads, remembering which of its words are which link
        words += p[at:m.start()]
        spans.append((len(words), len(words) + len(m[1]), m[2]))
        words, at = words + m[1], m.end()
    words += p[at:]
    # (what's quoted, the addresses it may be from): the link it sits wholly inside, or else any in the paragraph.
    said = [(next(g for g in m.groups() if g), [u for s, e, u in spans if s <= m.start() and m.end() <= e] or links) for m in QUOTE.finditer(words)]
    if p.startswith(">"):
        lines = [re.sub(r"^>\s?", "", l) for l in words.split("\n")]
        if len(lines) > 1 and re.match(r"\s*[—–-]", lines[-1]):  # the last line can say who said it
            lines.pop()
        said = [("\n".join(lines), links)]
    return said


def gather(d, md, say=print, fetch=True, live=False):
    """The messages and pages a story links to, each as it was written. Without `fetch`, only what's in the library or already kept."""
    f = d / "messages.json"
    kept = json.loads(f.read_text("utf-8")) if not live and f.exists() else {}
    db = library.connect() if not live and library.FILE.exists() else None
    links = (u for _, u in LINK.findall(md))
    if live:
        links = (u for p in paragraphs(md) for _, where in quotations(p) for u in where)
    new = [u for u in dict.fromkeys(links) if u.startswith(("http://", "https://")) and u not in kept]
    ours = {}
    for i in range(0, len(new) if db else 0, 400):  # asked for together, so a library of millions is gone through once
        for url, place, date, title, body in db.execute(f"select url, place, date, title, body from posts where url in ({','.join('?' * len(new[i:i + 400]))}) order by n", new[i:i + 400]):
            ours.setdefault(url, dict(place=place, date=date, title=title, body=[]))["body"].append(body)
    for url in new:
        if url in ours:
            # More than one row is the same message sent to several groups, or several passages from one page.
            passages = list(dict.fromkeys(ours[url]["body"]))
            kept[url] = dict(ours[url], body="\n\n".join(passages))
            if len(passages) > 1:
                kept[url]["passages"] = passages
        elif db and (many := db.execute("select count(*), count(distinct who) from posts where url >= ? and url < ?", (url + "#", url + "$")).fetchone())[0] > 1:
            say(f"  {url} is a whole file of {many[0]:,} messages by {many[1]:,} people, so words linked to it could be anybody's. Link the message itself: `thread` shows each one's address, which ends in #…")
        elif fetch:
            try:
                title, body = pages.read(url, fresh=live, citation=True)
                if not body.strip():
                    raise ValueError("the page came without any words")
                kept[url] = dict(place=re.sub(r"^https?://(www\.)?|/.*", "", url), date="", title=title, body=body, page=True)
            except (OSError, ValueError, web.Blocked) as e:
                say(f"  couldn't open {url} ({'the site asks programs to stay out' if isinstance(e, web.Blocked) else e})")
    kept = {u: m for u, m in kept.items() if u in md}
    if not live:
        f.write_text(json.dumps(kept, indent=1, ensure_ascii=False), "utf-8")
    return kept


def check(name, live=False):
    d = folder(name)
    md = (d / "story.md").read_text("utf-8")
    kept, bad, good, bare, unread = gather(d, md, live=live), [], 0, [], []
    for p in paragraphs(md):
        links = [u for _, u in LINK.findall(p)]
        for q, where in quotations(p):
            match = next((u for u in where if u in kept and supports(kept[u], q)), None)
            if match:
                if live:
                    print(f"  found “{q[:80]}” at {match}")
                good += 1
                continue
            if not where and len(q.split()) + len(UNSPACED.findall(q)) // 2 < 3:
                continue  # a word held at arm's length, not a quotation
            shut = [u for u in where if u.startswith("http") and u not in kept]
            elsewhere = next((u for u, m in kept.items() if u not in where and supports(m, q)), None)
            if live and where:
                (unread if shut else bad).append(f"“{q[:150]}”: " + ("couldn't open " + ", ".join(shut) if shut else "the reader opened the page and didn't see these words at " + ", ".join(where)))
                continue
            bad.append(f"“{q[:150]}”\n      " + (f"can't be checked: {shut[0]} couldn't be opened" if shut else f"{'has no link, but is' if not where else 'is not in what it links to, but is'} in {elsewhere}" if elsewhere else
                                                  "isn't, word for word, in what it links to" if where else "has no link to check it against"))
        if not links and not p.startswith(("#", "!", "---")):
            bare.append(p[:110].replace("\n", " ") if re.search(r"\d|“", p) else "")
        for u in links:
            if not u.startswith(("http", "#")) and not (d / u).exists():
                bad.append(f"links to {u}, which isn't in the story's folder")
        if library.mask(re.sub(r"\([^)\s]*\)", "", p)) != re.sub(r"\([^)\s]*\)", "", p):
            bad.append(f"may name or locate someone (an address, phone number, @name or profile): {p[:90]}")
    if live:
        print(f"{good} quotations found at their links today. Saved copies unchanged.")
    else:
        print(f"{good} quotations are word for word in the saved text. {len(kept)} messages and pages kept in {d / 'messages.json'}.")
    if bad:
        print(f"\n{len(bad)} to fix:", *[f"  - {b}" for b in bad], sep="\n")
    if unread:
        print(f"\n{len(unread)} couldn't be looked at today, which says nothing about whether they're right:", *[f"  - {u}" for u in unread], sep="\n")
    if any(bare):
        print("\nThese give a number, a date or a quotation, and link to nothing:", *[f"  - {b}…" for b in bare if b], sep="\n")
    long = len(re.sub(r"\]\([^)]*\)", "]", md).split())
    if long > 1000:
        print(f"\n{long:,} words. Readers asked for about 800: the fault every one of them found with these stories was length. Cut what wouldn't change what they think or do.")
    print("\nThis only shows the words are there. Whether they mean what the story says they mean is for someone to judge who didn't write it.")
    return not bad


def enclosures(d, md):
    """What a count was made from: tables and programs in the story's folder that it links to, carried inside the page so they can be opened anywhere."""
    out = {}
    for u in dict.fromkeys(u for _, u in LINK.findall(md)):
        f = d / u
        if "://" in u or u.startswith(("#", "/")) or ".." in u or f.suffix not in (".csv", ".tsv", ".py", ".txt", ".sql") or not f.is_file():
            continue
        text = f.read_text("utf-8", "replace")
        if f.suffix in (".csv", ".tsv"):
            rows = list(csv.reader(text.splitlines(), delimiter="\t" if f.suffix == ".tsv" else ","))
            cell = lambda c: f'<a href="{html.escape(c)}">{html.escape(c[:60])}</a>' if re.match(r"https?://\S+$", c) else html.escape(c)
            body = "<table>" + "".join("<tr>" + "".join(f"<{'th' if i == 0 else 'td'}>{cell(c)}</{'th' if i == 0 else 'td'}>" for c in r) + "</tr>" for i, r in enumerate(rows[:2000])) + "</table>"
            what = f"{u}, {max(0, len(rows) - 1):,} rows" + (", the first 2,000 shown" if len(rows) > 2000 else "")
        else:
            body, what = f"<pre>{html.escape(text)}</pre>", u
        out[u] = (f"file-{len(out)}", f'<details class="file" id="file-{len(out)}"><summary>{html.escape(what)}</summary>{body}</details>')
    return out


def inline(s, order):
    s = html.escape(s, quote=False)

    def link(m):
        u = html.unescape(m[2])
        if isinstance(order.get(u), str):
            return f'<a href="#{order[u]}">{m[1]}</a>'
        if u in order:
            return f'<a href="{html.escape(u)}" data-m="{order[u]}">{m[1]}</a>'
        return f'<a href="{html.escape(u)}">{m[1]}</a>' if re.match(r"https?://|#|[\w./-]+$", u) and not u.startswith("javascript") else m[1]
    s = LINK.sub(link, s)
    s = re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", s)
    return re.sub(r"(?<![\w*])\*(?!\s)(.+?)(?<!\s)\*(?![\w*])|(?<![\w/])_(?!\s)([^_]+?)(?<!\s)_(?![\w/])", lambda m: f"<em>{m[1] or m[2]}</em>", s)


def markdown(md, order):
    out = []
    for p in paragraphs(md):
        lines = p.split("\n")
        if m := re.match(r"(#{1,4}) (.*)", p):
            out.append(f"<h{len(m[1])}>{inline(m[2], order)}</h{len(m[1])}>")
            p = "\n".join(lines[1:]).strip()
            if not p:
                continue
            lines = p.split("\n")
        if p.startswith(">"):
            out.append("<blockquote>" + "<br>".join(inline(re.sub(r"^>\s?", "", l), order) for l in lines) + "</blockquote>")
        elif re.match(r"[-*] |\d+\. ", p):
            items = re.split(r"\n(?=[-*] |\d+\. )", p)
            tag = "ol" if p[0].isdigit() else "ul"
            out.append(f"<{tag}>" + "".join(f"<li>{inline(re.sub(r'^([-*]|[0-9]+[.]) ', '', i), order)}</li>" for i in items) + f"</{tag}>")
        elif all(l.strip().startswith("|") for l in lines) and len(lines) > 2:
            rows = [[c.strip() for c in l.strip().strip("|").split("|")] for l in lines if not re.fullmatch(r"[\s|:-]+", l)]
            out.append("<table>" + "".join("<tr>" + "".join(f"<{'th' if i == 0 else 'td'}>{inline(c, order)}</{'th' if i == 0 else 'td'}>" for c in r) + "</tr>" for i, r in enumerate(rows)) + "</table>")
        elif re.fullmatch(r"-{3,}|\*{3,}", p):
            out.append("<hr>")
        else:
            out.append(f"<p>{inline(p, order)}</p>")
    return "\n".join(out)


def coverage(d, kept):
    """Count only this story's sources. An exported story brings its own record."""
    saved, manifest = d / "searched.json", d / "places.json"
    ours = (library.HERE / "stories") in d.resolve().parents
    if saved.exists() and (not ours or not library.FILE.exists()):
        return json.loads(saved.read_text("utf-8"))
    result = dict(months={}, total=0, places=0)
    if not library.FILE.exists():
        return result
    used = json.loads(manifest.read_text("utf-8")) if manifest.exists() else [m["place"] for m in kept.values() if not m.get("page")]
    if not isinstance(used, list) or any(not isinstance(p, str) for p in used):
        raise ValueError("places.json should list the library names used for this story")
    names = sorted(set(used) - {printed.PLACE})
    if names:
        db = library.connect()
        try:
            marks = ",".join("?" for _ in names)
            # A crosspost is one message, even if two archives disagree about its date.
            rows = db.execute(f"""
                with messages as (
                    select min(nullif(date, '')) as first_date from posts where place in ({marks})
                    group by coalesce(nullif(key, ''), n)
                )
                select substr(first_date, 1, 7), count(*) from messages group by 1
            """, names)
            for month, count in rows:
                result["total"] += count
                if re.fullmatch(r"(19[89]\d|20\d\d)-(0[1-9]|1[0-2])", month or ""):
                    result["months"][month] = count
            result["places"] = db.execute(f"select count(distinct place) from posts where place in ({marks})", names).fetchone()[0]
        finally:
            db.close()
    result["scope"] = "selected" if manifest.exists() else "cited"
    saved.write_text(json.dumps(result), "utf-8")
    return result


def page(name):
    """The story as one self-contained page."""
    d = folder(name)
    md = (d / "story.md").read_text("utf-8")
    kept = gather(d, md, fetch=not (d / "messages.json").exists())  # `check` is what goes and asks; drawing the page again shouldn't knock on doors that said no
    order = {u: i for i, u in enumerate(u for u in dict.fromkeys(u for _, u in LINK.findall(md)) if u in kept)}
    files = enclosures(d, md)
    data = dict(coverage(d, kept), messages=[dict(kept[u], url=u) for u in order])
    sheet = (Path(__file__).parent / "story.html").read_text("utf-8")
    title = re.search(r"(?m)^# (.+)$", md)
    for mark, text in (("<!--TITLE-->", html.escape(LINK.sub(r"\1", title[1]) if title else d.name)), ("<!--STORY-->", markdown(md, {**order, **{u: at for u, (at, _) in files.items()}}) + "".join(part for _, part in files.values())),
                       ("/*DATA*/", json.dumps(data, ensure_ascii=False).replace("<", "\\u003c"))):
        sheet = sheet.replace(mark, text, 1)
    return sheet


def show(name, browser=True):
    out = folder(name) / "story.html"
    out.write_text(page(name), "utf-8")
    print(out)
    if browser:
        webbrowser.open(out.resolve().as_uri())
