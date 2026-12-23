"""Search the library and count matches against the archive that was searched."""
import re
import sqlite3
from contextlib import closing

from . import library

# An older or externally built library can have rows without a message key.
MESSAGE = "coalesce(nullif(key, ''), n)"
YEAR = "case when date glob '[0-9][0-9][0-9][0-9]*' then substr(date, 1, 4) end"


def count(n, unit):
    return f"{n:,} {unit}" + ("" if n == 1 else "s")


def snippet(body, query, size=340):
    """The part of a message where the words are, on one line."""
    s = re.sub(r"\s+", " ", library.own(body)).strip()
    unspaced = re.compile(f"[{library.UNSPACED}]")
    terms = [w for w in re.findall(r"\w+", query or "") if w not in ("AND", "OR", "NOT", "NEAR") and not w.isdigit() and (len(w) > 2 or unspaced.search(w))]
    # An English word by its beginning, so that "ringing" is found for "rings"; a Japanese one wherever it stands in the sentence.
    at = [m.start() for w in terms for m in [re.search(re.escape(w) if unspaced.search(w) else r"(?i)\b" + re.escape(w[:max(4, len(w) - 2)]), s)] if m]
    # Start where the most search words sit close together.
    best = max(at, key=lambda a: sum(a <= b < a + size for b in at)) if at else 0
    start = max(0, best - 80)
    return ("…" if start else "") + s[start:start + size] + ("…" if len(s) > start + size else "")


def place_filter(places):
    return "(" + " or ".join("place glob ?" for _ in places) + ")" if places else "1"


def scope(a):
    """The denominator uses the same place, date and writer filters as the matches."""
    cond, args = [place_filter(a.place)], list(a.place or [])
    if a.since or a.until:
        cond.append(f"({YEAR}) is not null")
    if a.since:
        cond.append("date >= ?")
        args.append(a.since)
    if a.until:
        # --until 1999 takes in 1999, and --until 1999-02 takes in that February.
        cond.append("substr(date, 1, length(?)) <= ?")
        args.extend([a.until, a.until])
    if a.who:
        cond.append("who = ?")
        args.append(a.who)
    return " and ".join(cond), args


def count_matches(db, source, cond, args):
    """Only summary rows leave SQLite, even when the query matches millions."""
    rows = db.execute(f"""
        with matching as (
            select {MESSAGE} as message, {YEAR} as year, place, who
            from {source} where {cond}
        )
        select 'total', null, count(distinct message), count(*),
               count(distinct nullif(who, '')),
               count(distinct case when who <> '' then message end)
        from matching
        union all
        select 'year', year, count(distinct message), null, null, null
        from matching group by year
        union all
        select 'place', place, count(*), null, null, null
        from matching group by place
    """, args)
    by_year, by_place = {}, {}
    for kind, bucket, hits, copies, people, known in rows:
        if kind == "total":
            total = hits, copies, people, hits - known
        elif kind == "year":
            by_year[bucket] = hits
        else:
            by_place[bucket] = hits
    return total, by_year, by_place


def bound_year(date):
    match = re.match(r"[0-9]{4}(?=-|$)", date or "")
    return int(match[0]) if match else None


def year_span(first, last):
    return f"{first:04d}" if first == last else f"{first:04d}–{last:04d}"


def show_years(db, a, cond, args, hits):
    coverage = dict(db.execute(f"""
        select {YEAR}, count(distinct {MESSAGE}) from posts where {cond} group by 1
    """, args))
    undated = coverage.pop(None, 0)
    print("  By year (distinct matches / distinct archived messages, per 10,000):")
    next_year = bound_year(a.since)
    for year, total in sorted(coverage.items()):
        year_number = int(year)
        if next_year is not None and next_year < year_number:
            print(f"    {year_span(next_year, year_number - 1)}: no archived messages in scope")
        matched = hits.get(year, 0)
        print(f"    {year}: {matched:,} / {total:,} ({matched * 10_000 / total:.5g} per 10,000)")
        next_year = year_number + 1
    last_year = bound_year(a.until)
    if next_year is not None and last_year is not None and next_year <= last_year:
        print(f"    {year_span(next_year, last_year)}: no archived messages in scope")
    elif not coverage:
        print("    No dated messages in scope.")
    if undated:
        print(f"    undated: {hits.get(None, 0):,} / {undated:,}")


def show_places(db, patterns, cond, args, hits, most=None):
    known = {p: (state, note) for p, state, note in db.execute(
        f"select place, state, note from places where {place_filter(patterns)}", patterns or [])}
    coverage = {p: (total, first, last, years) for p, total, first, last, years in db.execute(f"""
        select place, count(*), min({YEAR}), max({YEAR}), count(distinct {YEAR})
        from posts where {cond} group by place
    """, args)}
    print("  By place (matches / archived messages, including crossposts in each place):")
    listed = sorted(known.keys() | coverage.keys(), key=lambda p: (-hits.get(p, 0), p))
    for place in listed[:most]:
        total, first, last, years = coverage.get(place, (0, None, None, 0))
        state, note = known.get(place, (None, None))
        if total:
            dates = f"{year_span(int(first), int(last))}, {count(years, 'year')} with records" if years else "all messages undated"
        else:
            dates = "no archived messages in scope"
        print(f"    {place}: {hits.get(place, 0):,} / {total:,} ({dates})")
        if state != "done":
            print("      Collection unfinished." if place in known else "      Collection status unknown.")
        if note:
            print(f"      {note}")
    if most and len(listed) > most:
        print(f"    and {len(listed) - most} more; --count lists them all")
    if not (known or coverage):
        print("    No known places in scope.")


def run(a):
    scoped, scoped_args = scope(a)
    source, cond, args = "posts", scoped, scoped_args.copy()
    if a.query:
        source = "words join posts on n = words.rowid"
        cond += " and words match ?"
        args.append(library.asked(a.query))
    if a.regex:
        cond += " and regexp(?, posts.body)"
        args.append(a.regex)

    with closing(library.connect()) as db:
        # A collector can write while we search. All the counts and excerpts use one snapshot.
        db.execute("begin")
        try:
            counted = count_matches(db, source, cond, args)
        except sqlite3.OperationalError:
            if not a.query:
                raise
            words = library.plainly(a.query)
            if not words:
                raise SystemExit("There are no words in that search to look for.")
            args[len(scoped_args)] = words
            print(f"Some of that punctuation means something else to the search, so this looks for the words: {words}")
            counted = count_matches(db, source, cond, args)
        (total, copies, people, unknown), years, places = counted
        if total:
            print(f"{count(total, 'message')} in {count(len(places), 'place')}, {count(people, 'writer label')}"
                  + (f" ({unknown:,} without a known writer)" if unknown else ""))
            if copies > total:
                print(f"  {copies:,} matching archive rows before crossposts are counted once.")
        else:
            print("Nothing matched. Other words, spellings or languages may do it.")
        unnamed = not a.place
        if unnamed and places:
            # An archive with nothing in it, collected for some other story, would make a word look rarer in the years that archive covers.
            a.place = sorted(re.sub(r"([*?\[])", r"[\1]", p) for p in places)
            scoped, scoped_args = scope(a)
            print("  Out of everything in the places that had a match. To compare years fairly, name the places with --place.")
        print("  A message can count in multiple years if its archived copies have different dates.")
        show_years(db, a, scoped, scoped_args, years)
        show_places(db, a.place, scoped, scoped_args, places, most=15 if unnamed and not a.count else None)
        if not total or a.count or a.show <= 0:
            return
        show_matches(db, a, source, cond, args)


def show_matches(db, a, source, cond, args):
    order = {"best": "rank" if a.query else "date", "old": "date = '', date", "new": "date desc", "random": "random()"}[a.order]
    got = db.execute(f"""
        select n, place, date, who, posts.title, posts.body
        from {source} where {cond} order by {order} limit ?
    """, args + [a.show * 3])
    seen, shown = set(), 0
    for n, place, date, who, title, body in got:
        text = snippet(body, a.query or a.regex)
        if text[:120] in seen:
            continue
        seen.add(text[:120])
        print(f"\n[{n}] {(date or '')[:10] or 'undated'} {place}, {'person ' + who if who else 'writer unknown'}: {title[:90]}\n    {text}")
        shown += 1
        if shown == a.show:
            break
    print("\nRead one with its whole conversation: ./firsthand thread NUMBER")
