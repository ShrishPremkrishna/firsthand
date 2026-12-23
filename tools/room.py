"""The reading room: a page on this computer for wandering through what's been collected. It only reads, and only this computer can open it."""
import json
import re
import sqlite3
import sys
import threading
import urllib.parse as up
import webbrowser
from contextlib import closing
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from . import library, search, story

MONTH = "substr(date, 1, 7)"
STORIES = library.HERE / "stories"
_kept = {}


def months(rows):
    return {m: c for m, c in rows if re.fullmatch(r"(19[789]\d|20\d\d)-(0[1-9]|1[0-2])", m or "")}


def shelves(db):
    """Everything collected, by place and month. Counted again only when the library has changed."""
    mark = db.execute("select max(n), (select group_concat(state || note) from places) from posts").fetchone()
    if _kept.get("mark") != mark:
        by_place, by_month = {}, {}
        for place, month, c in db.execute(f"select place, {MONTH}, count(*) from posts group by 1, 2"):
            p = by_place.setdefault(place, dict(place=place, total=0, first="", last=""))
            p["total"] += c
            if months([(month, c)]):
                by_month[month] = by_month.get(month, 0) + c
                p["first"], p["last"] = min(p["first"] or month, month), max(p["last"], month)
        for place, state, note in db.execute("select place, state, note from places"):
            by_place.setdefault(place, dict(place=place, total=0, first="", last="")).update(note=note or "", unfinished=state != "done")
        _kept.update(mark=mark, home=dict(places=sorted(by_place.values(), key=lambda p: -p["total"]), months=by_month, total=sum(p["total"] for p in by_place.values())))
    return _kept["home"]


def told():
    out = []
    for f in sorted(STORIES.glob("*/story.md"), key=lambda f: -f.stat().st_mtime):
        md = f.read_text("utf-8", "replace")
        title, first = re.search(r"(?m)^# (.+)$", md), next((p for p in story.paragraphs(md) if not re.match(r"[#>|*_-]", p) or p.startswith("**")), "")
        words = lambda s: re.sub(r"[*_`]", "", story.LINK.sub(r"\1", s))
        out.append(dict(name=f.parent.name, title=words(title[1]) if title else f.parent.name, first=words(first)[:300]))
    return out


def home():
    empty = dict(places=[], months={}, total=0)
    if not library.FILE.exists():
        return dict(empty, stories=told())
    with closing(library.connect()) as db:
        return dict(shelves(db), stories=told())


def found(query, place="", since="", until="", order="old", skip=0):
    """Messages with these words, and how many there were each month."""
    cond, args = ["words match ?"], [library.asked(query)]
    if place:
        cond.append("place = ?"), args.append(place)
    if since:
        cond.append("date >= ?"), args.append(since)
    if until:
        cond.append("date <> '' and substr(date, 1, length(?)) <= ?"), args.extend([until, until])
    source = f"from words join posts on n = words.rowid where {' and '.join(cond)}"
    with closing(library.connect()) as db:
        try:
            by_month = db.execute(f"select {MONTH}, count(distinct {search.MESSAGE}) {source} group by 1", args).fetchall()
        except sqlite3.OperationalError:
            # Typed by a person: what looks like broken search grammar is usually just punctuation.
            args[0] = library.plainly(query)
            if not args[0]:
                return dict(total=0, months={}, messages=[])
            by_month = db.execute(f"select {MONTH}, count(distinct {search.MESSAGE}) {source} group by 1", args).fetchall()
        rows = db.execute(f"""select min(n), place, date, who, posts.title, posts.body {source} group by {search.MESSAGE}
                              order by {dict(old="date = '', date", new="date desc", best="min(n)")[order]} limit 40 offset ?""" if order != "best" else
                          f"select n, place, date, who, posts.title, posts.body {source} order by rank limit 40 offset ?", args + [skip]).fetchall()
        return dict(total=sum(c for _, c in by_month), months=months(by_month),
                    messages=[dict(n=n, place=p, date=(d or "")[:10], who=w, title=t, text=search.snippet(b, args[0], 420)) for n, p, d, w, t, b in rows])


def conversation(n):
    with closing(library.connect()) as db:
        row = db.execute("select thread, place from posts where n = ?", (n,)).fetchone()
        if not row:
            return dict(messages=[])
        got = db.execute("select n, date, who, title, body, url from posts where thread = ? and place = ? order by date = '', date, n limit 2000", row).fetchall()
    return dict(place=row[1], messages=[dict(n=n, date=d, who=w, title=t, body=b, url=u) for n, d, w, t, b, u in got])


class Room(BaseHTTPRequestHandler):
    def do_GET(self):
        at = up.urlsplit(self.path)
        q = {k: v[0] for k, v in up.parse_qs(at.query).items()}
        # A page elsewhere on the web could point its own name at this computer and read along. It can't change the name it asks for.
        if (self.headers.get("Host") or "").rsplit(":", 1)[0] not in ("127.0.0.1", "localhost"):
            return self.say(403, "text/plain", "This page is only for the computer it runs on.")
        try:
            if at.path == "/":
                return self.say(200, "text/html", (Path(__file__).parent / "room.html").read_text("utf-8"))
            if at.path == "/home":
                return self.json(home())
            if at.path == "/search":
                return self.json(found(q.get("q", ""), q.get("place", ""), q.get("since", ""), q.get("until", ""), q.get("order", "old") if q.get("order") in ("old", "new", "best") else "old", max(0, int(q.get("skip") or 0))))
            if at.path == "/thread":
                return self.json(conversation(int(q.get("n") or 0)))
            if m := re.fullmatch(r"/story/([\w.-]+)", up.unquote(at.path)):
                if m[1] in {s["name"] for s in told()}:
                    return self.say(200, "text/html", story.page(m[1]))
            self.say(404, "text/plain", "There's nothing here.")
        except (sqlite3.Error, ValueError, OSError, SystemExit) as e:
            self.say(500, "text/plain", str(e))

    def json(self, x):
        self.say(200, "application/json", json.dumps(x, ensure_ascii=False))

    def say(self, code, kind, body):
        body = body.encode("utf-8", "replace")
        self.send_response(code)
        self.send_header("Content-Type", kind + "; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *a):
        pass


class Server(ThreadingHTTPServer):
    daemon_threads = True

    def handle_error(self, request, address):
        if not isinstance(sys.exc_info()[1], ConnectionError):  # a browser that has moved on to the next search
            super().handle_error(request, address)


def serve(port=0, browser=True):
    server = Server(("127.0.0.1", port), Room)
    where = f"http://127.0.0.1:{server.server_port}/"
    print(f"The reading room is open at {where}\nOnly this computer can see it. Ctrl-C closes it.", flush=True)
    if browser:
        threading.Timer(.3, webbrowser.open, (where,)).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print()
    finally:
        server.server_close()
