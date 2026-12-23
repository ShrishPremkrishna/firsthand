"""Search counts from made-up archives with overlaps and missing years."""
import os
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

FIRSTHAND = Path(__file__).resolve().parents[1] / "firsthand"


class Search(unittest.TestCase):
    def setUp(self):
        # Other tests set FIRSTHAND_LIBRARY during discovery, before library is imported.
        from tools import library

        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.db = Path(scratch.name) / "posts.db"
        take = [
            ("desk.a", "trip", "1996-01-01", "upright tuning", "tuner"),
            ("desk.b", "trip", "1996-01-01", "upright tuning", ""),
            ("desk.a", "other", "1996-02-01", "pedal replacement", "tuner"),
            ("desk.b", "other", "1996-02-01", "pedal replacement", "tuner"),
            ("desk.b", "bench", "1996-09-04", "bench height", "maker"),
            ("desk.b", "wheel", "1997-03-01", "caster replacement", "tuner"),
            ("desk.a", "felt", "1999-01-01", "upright felt", "tuner"),
            ("desk.a", "paper", "", "upright trade brochure", ""),
            ("desk.b", "paper", "", "upright trade brochure", ""),
            ("desk.quiet", "concert", "1996-03-01", "concert programme", "maker"),
            ("unselected", "outside", "1998-01-01", "upright outside", "tuner"),
        ]
        with patch.object(library, "FILE", self.db):
            for place in sorted({r[0] for r in take} | {"desk.empty"}):
                adder = library.Adder(place)
                for p, key, date, body, who in take:
                    if p == place:
                        adder.add(body, f"https://example.invalid/{p}/{key}", date, who, key=key, network="fixture")
                if place == "desk.empty":
                    adder.state(note="Archive index found but no pages could be read.")
                else:
                    adder.state("done", "Some months are missing." if place == "desk.b" else "")
                adder.db.close()
        self.env = dict(os.environ, FIRSTHAND_LIBRARY=str(self.db))

    def search(self, *args):
        return subprocess.run(
            [sys.executable, str(FIRSTHAND), "search", *args],
            env=self.env, capture_output=True, text=True, check=True,
        ).stdout

    def test_words_typed_as_people_type_them(self):
        self.assertIn("1 message in 1 place", self.search("upright-felt", "--place", "desk.*"))
        self.assertIn("Nothing matched.", self.search("don't"))
        self.assertIn("looks for the words", self.search("upright felt?"))
        self.assertIn("1 message in 1 place", self.search("upright (felt", "--place", "desk.*"))
        empty = subprocess.run([sys.executable, str(FIRSTHAND), "search", "?!"], env=self.env, capture_output=True, text=True)
        self.assertEqual(empty.stderr.strip(), "There are no words in that search to look for.")
        odd = subprocess.run([sys.executable, str(FIRSTHAND), "places", "("], env=self.env, capture_output=True, text=True, check=True)
        self.assertIn("0 newsgroups", odd.stdout)

    def test_distinct_messages_and_archive_coverage(self):
        out = self.search("upright", "--place", "desk.*", "--count")
        self.assertIn("3 messages in 2 places, 1 writer label (1 without a known writer)", out)
        self.assertIn("5 matching archive rows", out)
        self.assertIn("1996: 1 / 4 (2500 per 10,000)", out)
        self.assertIn("1997: 0 / 1 (0 per 10,000)", out)
        self.assertIn("1998: no archived messages in scope", out)
        self.assertIn("1999: 1 / 1 (10000 per 10,000)", out)
        self.assertIn("undated: 1 / 1", out)
        self.assertIn("desk.a: 3 / 4", out)
        self.assertIn("desk.b: 2 / 5", out)
        self.assertIn("Some months are missing.", out)
        self.assertIn("desk.quiet: 0 / 1", out)
        self.assertIn("desk.empty: 0 / 0", out)
        self.assertIn("Collection unfinished.", out)
        self.assertIn("Archive index found but no pages could be read.", out)
        self.assertNotIn("unselected", out)
        self.assertNotIn("Read one", out)

    def test_an_archive_collected_for_another_story_does_not_make_a_word_look_rarer(self):
        out = self.search("felt", "--count")
        self.assertIn("1999: 1 / 1 (10000 per 10,000)", out)
        self.assertIn("1996: 0 / 2 (0 per 10,000)", out)  # desk.a alone, where the match is
        for other in ("desk.b", "desk.quiet", "desk.empty", "unselected"):
            self.assertNotIn(other, out)
        self.assertIn("name the places with --place", out)

    def test_zero_matches_respect_place_date_and_writer_filters(self):
        with closing(sqlite3.connect(self.db)) as db:
            tuner = db.execute("select who from posts where key = 'felt'").fetchone()[0]
        out = self.search(
            "upright", "--regex", "something absent", "--place", "desk.a", "--place", "desk.b",
            "--since", "1995-12", "--until", "1997-02", "--who", tuner,
        )
        self.assertIn("Nothing matched.", out)
        self.assertIn("1995: no archived messages in scope", out)
        self.assertIn("1996: 0 / 2 (0 per 10,000)", out)
        self.assertIn("1997: no archived messages in scope", out)
        self.assertIn("desk.a: 0 / 2", out)
        self.assertIn("desk.b: 0 / 1", out)
        self.assertNotIn("desk.quiet", out)
        self.assertNotIn("undated", out)

    def test_full_text_combines_with_regex_and_still_shows_ranked_excerpts(self):
        out = self.search("upright", "--regex", "felt", "--place", "desk.*", "--show", "1")
        self.assertIn("1 message in 1 place, 1 writer label", out)
        self.assertIn("upright felt", out)
        self.assertIn("Read one with its whole conversation", out)
        self.assertNotIn("upright tuning", out)
        self.assertIn("desk.b: 0 / 5", out)

    def test_regex_only_and_empty_date_ranges(self):
        out = self.search("--regex", "pedal", "--place", "desk.*", "--until", "1996-02")
        self.assertIn("2 matching archive rows", out)
        self.assertIn("1996: 1 / 2 (5000 per 10,000)", out)
        self.assertIn("pedal replacement", out)
        empty = self.search("upright", "--place", "desk.*", "--since", "2001", "--until", "2004", "--count")
        self.assertIn("2001–2004: no archived messages in scope", empty)
        self.assertIn("desk.a: 0 / 0", empty)

    def test_conflicting_crosspost_dates_count_within_each_year(self):
        with closing(sqlite3.connect(self.db)) as db, db:
            db.execute("update posts set date = '1997-01-01' where place = 'desk.b' and key = 'trip'")
        out = self.search('"upright tuning"', "--place", "desk.*", "--count")
        self.assertIn("1 message in 2 places, 1 writer label", out)
        self.assertIn("1996: 1 / 4 (2500 per 10,000)", out)
        self.assertIn("1997: 1 / 2 (5000 per 10,000)", out)
