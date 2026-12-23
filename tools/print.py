"""Printed matter: the Internet Archive searches inside the text of millions of scanned books, magazines, manuals and newsletters."""
import json
import re
import urllib.parse as up

from . import library, web

PLACE = "print (archive.org)"


def search(query, show=20, since=None, until=None, say=print):
    """Print the passages that match, and keep them in the library so a story can quote them. Returns how many books matched."""
    if since or until:
        query = f"({query}) AND date:[{since or '1000'} TO {until or '2100'}]"
    a, page, shown, total = library.Adder(PLACE, "archive.org full-text search"), 1, 0, 0
    while shown < show:
        got = json.loads(web.get("https://archive.org/services/search/beta/page_production/?" + up.urlencode(dict(service_backend="fts", user_query=query, hits_per_page=min(show, 50), page=page)), wait=110))
        hits = got["response"]["body"]["hits"]
        total = hits["total"]
        if page == 1:
            say(f"{total:,} books, magazines and papers match")
        for h in hits["hits"]:
            f = h["fields"]
            parts = [re.sub(r"\s+", " ", re.sub(r"\{\{\{|\}\}\}", "", t)).strip() for t in h.get("highlight", {}).get("text", [])]
            if not parts:
                continue
            words = re.sub(r'\b(AND|OR|NOT)\b|\bdate:\[.*?\]|~\d+|[()]', " ", query)
            url = f"https://archive.org/details/{f['identifier']}?" + up.urlencode(dict(q=re.sub(r"\s+", " ", words).strip()))
            title, by = str(f.get("title", "")), f.get("creator") or ""
            by = ", ".join(by[:2]) if isinstance(by, list) else by
            # A magazine's issue carries its whole date in its name. A bare year in a title is as often what a book is about as when it was printed.
            date = str(f.get("date") or (re.search(r"\b(?:1[5-9]|20)\d\d-\d\d-\d\d\b", f"{f['identifier']} {title}") or [""])[0])[:10]
            body = "\n\n".join(parts)
            a.add(body, url, date, by, title, key=f"{url}#{library.opaque(body)}")  # one book can hold many passages
            shown += 1
            say(f"\n{date[:4] or 'undated'}  {title[:110]}" + (f", {by[:60]}" if by else "") + f"\n{url}")
            for t in parts:
                say(f"    …{t[:420]}…")
        page += 1
        if len(hits["hits"]) < min(show, 50):
            break
    a.nameless = 0  # a book with no author named isn't a message whose writer we couldn't tell
    a.state("done", "passages found by `print`, not messages. Dates are of the printing, which may be long after what's described")
    return total
