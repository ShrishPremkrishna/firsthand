"""The reading room, over a made-up library and by its real address."""
import json
import os
import subprocess
import sys
import tempfile
import unittest
import urllib.error
import urllib.request
from pathlib import Path
from unittest.mock import patch

FIRSTHAND = Path(__file__).resolve().parents[1] / "firsthand"


class Room(unittest.TestCase):
    def setUp(self):
        from tools import library

        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        db = Path(scratch.name) / "posts.db"
        with patch.object(library, "FILE", db):
            for place in ("desk.a", "desk.b"):
                a = library.Adder(place)
                a.add("The kettle boiled over", "https://example.invalid/1", "1996-02-03 10:00", "Ada", "Kettles", thread="t", key="1", network="n")
                a.add("> The kettle boiled over\nIt's odd, mine never did.", "https://example.invalid/2", "1997-03-04 10:00", "Bob", "Re: Kettles", thread="t", key="2", network="n")
                a.state("done")
                a.db.close()
        self.room = subprocess.Popen([sys.executable, "-u", str(FIRSTHAND), "open", "--no-browser"], env=dict(os.environ, FIRSTHAND_LIBRARY=str(db)), stdout=subprocess.PIPE, text=True)
        self.addCleanup(lambda: (self.room.terminate(), self.room.wait(), self.room.stdout.close()))
        self.at = self.room.stdout.readline().split()[-1]

    def get(self, path, **headers):
        with urllib.request.urlopen(urllib.request.Request(self.at + path, headers=headers), timeout=10) as r:
            return json.loads(r.read())

    def test_wandering(self):
        home = self.get("home")
        self.assertEqual((home["total"], home["months"]), (4, {"1996-02": 2, "1997-03": 2}))
        got = self.get("search?q=kettle")
        self.assertEqual((got["total"], got["months"], len(got["messages"])), (1, {"1996-02": 1}, 1))  # sent to two places, said once; quoting it isn't saying it
        talk = self.get(f"thread?n={got['messages'][0]['n']}")
        self.assertEqual([m["date"] for m in talk["messages"]], ["1996-02-03 10:00", "1997-03-04 10:00"])
        self.assertEqual(self.get("search?q=it%27s+(odd")["total"], 1)  # what a person types isn't search grammar
        self.assertEqual(self.get("search?q=odd&until=1996-12")["total"], 0)

    def test_another_site_cannot_read_along(self):
        with self.assertRaises(urllib.error.HTTPError) as e:
            self.get("home", Host="elsewhere.example")
        self.assertEqual(e.exception.code, 403)
        e.exception.close()
