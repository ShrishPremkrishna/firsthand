"""Where people talked, and how to collect each kind of place."""
import re

from . import boards, library, lists, usenet

def find(words):
    """Newsgroups by name, from newsgroups.txt: each with roughly how many messages it has."""
    try:
        rx = re.compile("|".join(words), re.I)
    except re.error:  # a bracket or a star typed as itself
        rx = re.compile("|".join(map(re.escape, words)), re.I)
    hits = [(int(n), g) for g, n in (l.split() for l in open(library.HERE / "newsgroups.txt")) if rx.search(g)]
    for n, g in sorted(hits, reverse=True)[:80]:
        print(f"{g}  about {n:,} messages")
    print(f"\n{len(hits)} newsgroups have those words in their names" + (", biggest 80 shown" if len(hits) > 80 else "") + ". The full list is newsgroups.txt.")
    print("Names are a poor guide to what was said: think of who would have talked about it, in passing, somewhere else. PLACES.md has the kinds of place this can't list.")


def get(place, only=None, archived=False):
    say = lambda s: print(s, flush=True)
    if archived:
        return boards.get_archived(place, say, only)
    if place.startswith("hn:thread:"):
        return lists.hacker_news_thread(place[10:], say)
    if place.startswith("hn:"):
        return lists.hacker_news(place[3:], say)
    if m := re.fullmatch(r"stackexchange:([a-z.]+)/(.+)", place):
        return lists.stack_exchange(m[1], m[2], say)
    if place.startswith("http"):
        return (re.search(r"pipermail|/mbox|/archives?/", place) and lists.mailing_list(place, say)) or boards.get(place, say, only)
    if re.fullmatch(r"[a-z0-9-]+(\.[a-z0-9+_-]+)+", place):
        return usenet.get(place, say)
    raise SystemExit("don't know what that is. A newsgroup (misc.rural), an address (https://…), hn:words, hn:thread:ITEM_ID or stackexchange:site/words.")
