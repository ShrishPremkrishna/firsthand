"""Single web pages: as they are now, and as the Internet Archive saw them over the years."""
import re
import shutil
import subprocess
import tempfile
import urllib.parse as up
from pathlib import Path

from . import boards, library, lists, usenet, web


def pdf(url, fresh=False):
    """The words in a PDF, if this computer has something that can take them out."""
    if fresh:
        with tempfile.TemporaryDirectory() as tmp:
            return extract(url, Path(tmp) / "page.pdf", temporary=True)
    into = library.HERE / "library" / "fetched" / (re.sub(r"[^\w.-]+", "_", url.split("//")[-1])[-120:].removesuffix(".pdf") + ".pdf")
    return extract(url, into)


def extract(url, into, temporary=False):
    web.download(url, into)
    if shutil.which("pdftotext"):
        return subprocess.run(["pdftotext", "-layout", str(into), "-"], capture_output=True, text=True).stdout
    try:
        import pypdf
    except ImportError:
        where = "" if temporary else f", saved as {into}"
        raise ValueError(f"it's a PDF{where}. Read it with your own tools, or install poppler (or `pip install pypdf`) and try again") from None
    return "\n\n".join(f"[page {i}]\n{p.extract_text()}" for i, p in enumerate(pypdf.PdfReader(str(into)).pages, 1))


def read(url, fresh=False, citation=False):
    """A board or list permalink is evidence from one message, even without a local library."""
    url, _, fragment = url.partition("#")
    if up.urlsplit(url).path.lower().endswith(".pdf"):
        return url.rsplit("/", 1)[-1], library.mask(pdf(url, fresh))
    if re.search(lists.FILES, up.urlsplit(url).path):
        # A file of a mailing list's messages: what was written, without the lines that say who wrote it.
        letters = lists.letters(web.get_bytes(url))
        if fragment:
            for head, body in letters:
                if library.opaque(head.get("message-id") or f"{url}:{len(body)}:{body[:200]!r}") == fragment:
                    return library.mask(usenet.words(head.get("subject", ""))), library.mask(usenet.text(head, body))
            raise ValueError("the linked message wasn't found in the archive file")
        said = [f"[{usenet.when(head) or 'undated'}] {usenet.words(head.get('subject', ''))}\n{usenet.text(head, body)}" for head, body in letters]
        if citation and len(said) > 1:
            raise ValueError("this file holds several messages. Link the one you mean")
        if said:
            return url.rsplit("/", 1)[-1], library.mask("\n\n".join(said))
    h = web.get(url)
    if h.startswith("%PDF"):
        return url.rsplit("/", 1)[-1], library.mask(pdf(url, fresh))
    said = boards.messages(h, url)[1]
    if fragment and (said or re.fullmatch(r"(?:post-?|p|msg|findComment-)\d+", fragment)):
        for _, _, _, body, link in said:
            if link == url + "#" + fragment:
                return "", library.mask(body)
        raise ValueError("the linked post wasn't found on this page")
    if citation and len(said) > 1:
        raise ValueError("this page holds several posts. Link the one you mean")
    if said:  # a board's page: what people wrote, without the names, home towns and joining dates beside it
        return boards.title_of(h), library.mask("\n\n".join(f"[{date or 'undated'}, {link}]\n{body}" for _, _, date, body, link in said))
    return boards.title_of(h), library.mask(everything(h))


def everything(h):
    """All the words on a page that isn't a board's, including whatever it sets apart as a quotation."""
    return boards.text(re.sub(r"(?i)</?(blockquote|aside)\b[^>]*>", "\n", h))


def history(url, phrase=None, limit=80, say=lambda s: None):
    """Each different copy of a page: when it was saved, whether it had the phrase, and where to see it."""
    until = web.copies_until(url)
    listed = lambda collapse: [r[0] for r in web.get_json("https://web.archive.org/cdx/search/cdx?" + up.urlencode(dict(url=url, output="json", fl="timestamp", filter="statuscode:200", collapse=collapse, to=until, limit=5000)))[1:]]
    stamps, kind = listed("digest"), "different copies"
    if len(stamps) == 5000:
        # The list stops at its 5,000th copy, which for a much-saved page is years before the last one: example.com's stopped in 2021. One copy a month reaches the end.
        stamps, kind = listed("timestamp:6"), "months with a copy (it has more than 5,000 copies, so this takes one from each month)"
    if len(stamps) > limit:  # spread evenly over the years, and always the first and last
        say(f"The Internet Archive has {len(stamps):,} {kind}. Reading {limit}, spread evenly: a change happened somewhere between two of the rows below, "
            "and anything that came and went between them won't show. Open the copies either side of a change to narrow it down.")
        stamps = [stamps[round(i * (len(stamps) - 1) / (limit - 1))] for i in range(limit)]
    flat = lambda s: re.sub(r"\s+", " ", s).lower()
    for t in stamps:
        copy = f"https://web.archive.org/web/{t}/{url}"
        try:
            if not phrase:
                yield t, None, copy
                continue
            page = web.get(copy.replace(t, t + "id_", 1))
            # A successful response can be an empty app shell. Don't date a change from it.
            content = re.sub(r"(?is)<(head|nav|footer|header)\b[^>]*>.*?</\1>", "", page)
            if not everything(content).strip():
                yield t, None, f"no readable text in this copy  {copy}"
                continue
            yield t, flat(phrase) in flat(everything(page)), copy
        except (OSError, ValueError, web.Blocked) as e:
            yield t, None, f"could not be read ({e})  {copy}"
