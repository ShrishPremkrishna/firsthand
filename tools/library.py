"""The library: every message collected, in one SQLite file that any program can read.

    posts   n, place, thread, parent, key, date, who, title, body, url
            A message sent to three newsgroups is here three times, once in each, with the same `key`.
    words   full-text index of what each person wrote themselves, without the lines they quoted. Join on rowid = n.
            Chinese, Japanese and Korean are indexed a character at a time: `./firsthand search` allows for that, and
            your own `match` should go through `library.asked("感想戦")`.

`date` is UTC, "YYYY-MM-DD HH:MM". `who` is a made-up label, the same for one person throughout a place (or throughout
Usenet), so someone can be followed over the years without their name being kept.
"""
import hashlib
import os
import re
import secrets
import sqlite3
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent
FILE = Path(os.environ.get("FIRSTHAND_LIBRARY", HERE / "library" / "posts.db"))
EDITION = 4  # goes up whenever messages or people are told apart differently, since adding to an older library would then count things twice
SAME_MESSAGES = 3  # an edition that differed only in how words were indexed: its messages stay, and its index is made again
# Written without spaces between words, so a search has to be able to start at any character.
UNSPACED = "\u3005-\u3007\u3040-\u30ff\u3400-\u4dbf\u4e00-\u9fff\uac00-\ud7a3\uf900-\ufaff\uff66-\uff9f\U00020000-\U0002fa1f"
SHAPE = """
create table if not exists posts (n integer primary key, place text, thread text, parent text, key text,
    date text, who text, title text, body text, url text, unique(place, key));
create index if not exists by_place on posts(place, date);
create index if not exists by_thread on posts(thread);
create index if not exists by_who on posts(who);
create index if not exists by_url on posts(url);
create virtual table if not exists words using fts5(title, body, content='', tokenize='unicode61');
create table if not exists places (place text primary key, source text, state text, note text, checked text);
create table if not exists secret (salt text);
"""


def apart(s):
    """Each Chinese, Japanese or Korean character as a word of its own, which is how the index keeps them."""
    return re.sub(f"([{UNSPACED}])", r" \1 ", s)


def asked(query):
    """A search as the index needs it: 感想戦 becomes the phrase "感 想 戦", found wherever those characters stand together."""
    # don't and party-line, typed bare, are search grammar gone wrong; as phrases they find what was meant.
    return re.sub(rf'"[^"]*"|\w*[{UNSPACED}]\w*|\w+(?:[\'’-]\w+)+', lambda m: apart(m[0]) if m[0][0] == '"' else f'"{apart(m[0]).strip()}"', query)


def plainly(query):
    """The words of a search that isn't good grammar, each looked for as it stands."""
    return asked(" ".join(f'"{w}"' for w in re.findall(r"\w+(?:['’-]\w+)*", query)))


def index(db, n, title, body):
    title = "" if re.match(r"(?i)\s*(re|aw|sv|antw)\s*:", title) else title
    db.execute("insert into words(rowid,title,body) values (?,?,?)", (n, apart(title), apart(own(body))))


def connect(write=False):
    if write:
        FILE.parent.mkdir(parents=True, exist_ok=True)
        db = sqlite3.connect(str(FILE), timeout=600)
        made = db.execute("pragma user_version").fetchone()[0]
        if made == SAME_MESSAGES:
            print("Reading the library's words again for this firsthand, once: a minute or two for each million messages.", file=sys.stderr, flush=True)
            db.execute("drop table if exists words")
            db.executescript(SHAPE)
            for row in db.execute("select n, title, body from posts"):
                index(db, *row)
            db.execute(f"pragma user_version = {EDITION}")
            db.commit()
        elif made != EDITION and db.execute("select 1 from sqlite_master where name = 'posts'").fetchone():
            raise SystemExit(f"{FILE} was made by {'an earlier' if made < EDITION else 'a later'} firsthand, which told messages and people apart differently. "
                             "Adding to it would count the same messages twice. Move that file aside (stories keep their own copies of what they quote) and collect again.")
        db.execute("pragma journal_mode=wal")
        db.execute("pragma synchronous=normal")
        db.executescript(SHAPE)
        db.execute(f"pragma user_version = {EDITION}")
        if not db.execute("select 1 from secret").fetchone():
            db.execute("insert into secret values (?)", (secrets.token_hex(16),))
            db.commit()
    else:
        if not FILE.exists():
            raise SystemExit("The library is empty. Find somewhere people talked with `./firsthand places`, then `./firsthand get` it.")
        db = sqlite3.connect(FILE.as_uri() + "?mode=ro", uri=True, timeout=600)
        if db.execute("pragma user_version").fetchone()[0] == SAME_MESSAGES:
            db.close()
            connect(True).close()
            return connect()
    db.create_function("regexp", 2, lambda p, s: bool(re.search(p, s or "", re.I)))
    return db


def opaque(s):
    """Stands for a message's own number, which often has its writer's address inside it."""
    return hashlib.sha256(s.encode("utf-8", "replace")).hexdigest()[:16] if s else ""


def own(body):
    """What this person wrote, without the lines they were quoting."""
    return "\n".join(l for l in body.split("\n") if not re.match(r"\s{0,3}(?:[A-Za-z]{0,4}[>|]|:\s)", l))


PROFILE = re.compile(r"https?://\S*?(?:/@|/profile/|/members?/|/users?/|/u/|member\.php|memberlist\.php)\S*")
EMAIL = re.compile(r"(?<![\w.+-])[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
HANDLE = re.compile(r"(?<![\w/.])(?:@|/?u/)[A-Za-z0-9_][\w.-]*\w")
PHONE = re.compile(r"(?<![\w/=.,+-])(?:\+\d[\d ().-]{7,16}\d|(?:1[ .-])?(?:\(\d{3}\) ?|\d{3}[ .-])\d{3}[ .-]\d{4})(?![\d-])")


def mask(s):
    """Take out email addresses, phone numbers, @names and links to people's profiles."""
    if "http" in s:
        s = PROFILE.sub("[profile link]", s)
    if "@" in s:
        s = EMAIL.sub("[email]", s)
    if "@" in s or "u/" in s:
        s = HANDLE.sub("@[name]", s)
    return PHONE.sub("[phone]", s)


class Adder:
    """Adds posts in batches. A post already in the library, by its key, is left as it is."""

    def __init__(self, place, source=""):
        self.db, self.place, self.batch, self.new, self.seen, self.nameless = connect(True), place, [], 0, 0, 0
        self.salt = self.db.execute("select salt from secret").fetchone()[0]
        self.db.execute("insert into places values (?,?,'','','') on conflict(place) do update set source=excluded.source", (place, source))
        self.db.commit()

    def person(self, name, network):
        name = (name or "").strip().lower()
        return hashlib.sha256(f"{self.salt}|{network}|{name}".encode()).hexdigest()[:12] if name else ""

    def add(self, body, url, date="", author="", title="", thread="", parent="", key="", network=""):
        self.seen += 1
        self.nameless += not author
        self.batch.append((self.place, thread or url, parent, key or url, date, self.person(author, network or self.place),
                           mask(title or "").strip(), mask(body or "").strip(), url))
        if len(self.batch) >= 2000:
            self.flush()

    def flush(self):
        for row in self.batch:
            n = self.db.execute("insert or ignore into posts(place,thread,parent,key,date,who,title,body,url) values (?,?,?,?,?,?,?,?,?)", row)
            if n.rowcount:
                self.new += 1
                index(self.db, n.lastrowid, row[6], row[7])
        self.db.commit()
        self.batch = []

    def state(self, state=None, note=None):
        """Remember how far a long walk got (`state`), and anything a reader must know about this place, such as a gap (`note`)."""
        self.flush()
        if note is not None and self.nameless > self.seen * .05:
            note += ("; " if note else "") + f"couldn't tell who wrote {self.nameless:,} of these messages, so don't assume two of them are different people"
        for col, val in (("state", state), ("note", note)):
            if val is not None:
                self.db.execute(f"update places set {col}=? where place=?", (val, self.place))
        self.db.execute("update places set checked=? where place=?", (time.strftime("%Y-%m-%d"), self.place))
        self.db.commit()

    def resume(self):
        return self.db.execute("select state from places where place=?", (self.place,)).fetchone()[0]
