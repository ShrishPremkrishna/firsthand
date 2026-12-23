"""A saved clip, a message and a page today are three different things."""
import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from tools import library, pages, story, web


class Sources(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.d = Path(tmp.name)
        db = patch.object(library, "FILE", self.d / "posts.db")
        db.start()
        self.addCleanup(db.stop)
        self.url = "https://forum.example/t/123#post-9"
        self.md = self.d / "story.md"
        self.md.write_text(f'[“They closed it in April”]({self.url})', encoding="utf-8")
        self.saved = self.d / "messages.json"
        self.saved.write_text(json.dumps({self.url: dict(place="forum", date="", title="", body="They closed it in April.")}))

    def check(self, live=False):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            ok = story.check(str(self.d), live=live)
        return ok, out.getvalue()

    def test_menu_is_not_a_quote_and_never_replaces_the_kept_copy(self):
        with patch.object(web, "get", return_value='<nav>Log in</nav><script>They closed it in April</script>') as get:
            self.assertTrue(self.check()[0])
            get.assert_not_called()
            before = self.saved.read_bytes()
            self.assertIn("0 quotations found", self.check(live=True)[1])
            self.assertIn("couldn't be looked at today", self.check(live=True)[1])
        self.assertEqual(self.saved.read_bytes(), before)

    def test_a_long_story_is_told_so(self):
        self.md.write_text("A word. " * 600)
        self.assertIn("1,200 words", self.check()[1])
        self.md.write_text("A word. " * 300)
        self.assertNotIn("words.", self.check()[1])

    def test_live_checks_the_linked_message_not_another_reply_on_the_page(self):
        def board(a, b):
            return ''.join(f'<article data-content="post-{n}"><div class="bbWrapper">{body}</div></article>' for n, body in [(8, a), (9, b)])
        for text, ok in [(board("They closed it in April", "No."), False), (board("No.", "They closed it in April"), True)]:
            with patch.object(web, "get", return_value=text):
                self.assertEqual(self.check(live=True)[0], ok)
        with patch.object(web, "get", side_effect=web.Blocked(self.url)):
            ok, report = self.check(live=True)
            self.assertTrue(ok)  # nobody has shown the words are wrong
            self.assertIn("stay out", report)
            self.assertIn("couldn't be looked at today", report)

    def test_a_table_behind_a_count_travels_inside_the_page(self):
        self.md.write_text(f'[“They closed it in April”]({self.url}) and [the 2 notices](notices.csv), not [this](../secret.csv)', encoding="utf-8")
        (self.d / "notices.csv").write_text("date,words\n1999-01-01,<b>shut</b>\n2001-02-03,open\n", encoding="utf-8")
        with contextlib.redirect_stdout(io.StringIO()):
            story.show(str(self.d), browser=False)
        page = (self.d / "story.html").read_text("utf-8")
        self.assertIn('<a href="#file-0">the 2 notices</a>', page)
        self.assertIn("notices.csv, 2 rows", page)
        self.assertIn("&lt;b&gt;shut&lt;/b&gt;", page)
        self.assertNotIn("secret.csv</summary>", page)

    def test_an_ellipsis_cannot_join_different_messages_or_a_title(self):
        self.saved.unlink()
        a = library.Adder("places", "test")
        a.add("They closed it", self.url, title="in April", key="1")
        a.add("in April", self.url, key="2")
        a.state("done")
        for q in ("They closed it in April", "They closed it… in April", "[words supplied by me]"):
            self.md.write_text(f'[“{q}”]({self.url})', encoding="utf-8")
            self.assertFalse(self.check()[0])
        self.md.write_text(f'[“They closed it”]({self.url})', encoding="utf-8")
        self.assertTrue(self.check()[0])

    def test_timeline_counts_a_crosspost_once_and_leaves_out_other_stories(self):
        for name, key in [("first", "a"), ("second", "a"), ("other", "b")]:
            a = library.Adder(name)
            a.add("An update", "https://example.org/" + key, date="1999-04-02", key=key)
            a.state("done")
        with patch.object(library, "HERE", self.d.parent):
            counts = story.coverage(self.d, {"a": {"place": "first"}})
            self.assertEqual((counts["total"], counts["places"]), (1, 1))
            (self.d / "searched.json").unlink()
            (self.d / "places.json").write_text('["first", "second", "missing"]')
            counts = story.coverage(self.d, {})
            self.assertEqual((counts["total"], counts["places"], counts["months"]), (1, 2, {"1999-04": 1}))

    def test_a_menu_is_not_evidence_the_phrase_disappeared(self):
        copies = [["timestamp"], ["20010101000000"], ["20020101000000"], ["20030101000000"]]
        shell = "<head><title>Site</title></head><nav>Sign in</nav><script>load()</script>"
        with patch.object(web, "copies_until", return_value="20261221"), patch.object(web, "get_json", return_value=copies), \
                patch.object(web, "get", side_effect=["<p>Still open</p>", shell, OSError("unavailable")]):
            results = list(pages.history("https://example.org/", "Still open"))
        self.assertEqual([x[1] for x in results], [True, None, None])
        for stamp, _, message in results:
            self.assertIn(stamp, message)

    def test_a_monthly_archive_resolves_to_one_message(self):
        raw = b"".join(b"From aaa Fri Mar 5 00:00:00 1999\nMessage-ID: <" + n + b">\n\n" + words + b"\n"
                       for n, words in [(b"a", b"They closed it in April"), (b"b", b"No.")])
        u = "https://lists.example/1999-03.txt#"
        with patch.object(web, "get_bytes", return_value=raw):
            self.assertNotIn("April", pages.read(u + library.opaque("<b>"))[1])
            self.assertIn("April", pages.read(u + library.opaque("<a>"))[1])
            with self.assertRaises(ValueError):
                pages.read(u + library.opaque("<gone>"))
