"""Hacker News conversation collection; all people and text here are invented."""
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from tools import library, lists, places


class HackerNewsConversation(unittest.TestCase):
    def setUp(self):
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        db = patch.object(library, "FILE", Path(scratch.name) / "posts.db")
        db.start()
        self.addCleanup(db.stop)

    def test_comment_hit_collects_the_story_and_every_branch(self):
        items = {
            1: {"id": 1, "type": "story", "title": "A question", "text": "searched premise", "by": "story_writer", "time": 100, "kids": [2, 3]},
            2: {"id": 2, "type": "comment", "parent": 1, "text": "matched words here", "by": "first_reply", "time": 101, "kids": [4]},
            3: {"id": 3, "type": "comment", "parent": 1, "text": "a reply with none of the searched words", "by": "correction", "time": 102},
            4: {"id": 4, "type": "comment", "parent": 2, "text": "a follow up", "by": "follow_up", "time": 103},
        }
        existing = library.Adder("news.ycombinator.com", "hn:matched words")
        existing.add("matched words here", "https://news.ycombinator.com/item?id=2", thread="hn:1", key="https://news.ycombinator.com/item?id=2")
        existing.state("done")
        with patch.object(lists.web, "get_json", side_effect=lambda url: items[int(url.split("/")[-1].split(".")[0])]):
            lists.hacker_news_thread("3", say=lambda _: None)

        rows = library.connect().execute(
            "select key, thread, parent, body from posts where place = 'news.ycombinator.com' order by n"
        ).fetchall()
        by_id = {int(r[0].split("=")[-1]): r for r in rows}
        self.assertEqual(set(by_id), {1, 2, 3, 4})
        self.assertEqual(len(rows), 4)  # the matching hit already in the library was not duplicated
        self.assertEqual({r[1] for r in rows}, {"hn:1"})
        self.assertEqual(by_id[2][2], by_id[1][0])
        self.assertEqual(by_id[3][2], by_id[1][0])
        self.assertEqual(by_id[4][2], by_id[2][0])
        self.assertIn("none of the searched words", by_id[3][3])

    def test_deleted_parent_still_leads_to_replies_and_gaps_are_reported(self):
        items = [{"id": 1, "type": "story", "title": "Question", "kids": [2, 4]},
                 {"id": 2, "type": "comment", "deleted": True, "kids": [3]},
                 {"id": 3, "type": "comment", "parent": 2, "text": "Correction"}, None]
        messages = []
        with patch.object(lists.web, "get_json", side_effect=items):
            lists.hacker_news_thread("1", say=messages.append)
        self.assertIn("1 linked items were unavailable", messages[0])
        self.assertIn("skipped 1 deleted", messages[0])
        self.assertEqual(library.connect().execute("select count(*) from posts").fetchone()[0], 2)

    def test_a_connection_that_fails_leaves_the_conversation_unfinished(self):
        items = [{"id": 1, "type": "story", "title": "Question", "text": "Is it so?", "kids": [2]}, TimeoutError("timed out")]
        with patch.object(lists.web, "get_json", side_effect=items), self.assertRaises(OSError):
            lists.hacker_news_thread("1", say=lambda _: None)
        db = library.connect()
        self.assertEqual(db.execute("select count(*) from posts").fetchone()[0], 1)
        self.assertNotEqual(db.execute("select state from places").fetchone()[0], "done")

    def test_requires_a_numeric_item_id(self):
        with self.assertRaisesRegex(ValueError, "numeric ID"):
            lists.hacker_news_thread("not-an-id", say=lambda _: None)

    def test_get_route_accepts_the_item_id_from_a_hit_link(self):
        with patch.object(places.lists, "hacker_news_thread") as collect:
            places.get("hn:thread:51003559")
        collect.assert_called_once_with("51003559", unittest.mock.ANY)


if __name__ == "__main__":
    unittest.main()
