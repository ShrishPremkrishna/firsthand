"""Made-up people and pages only. Nothing here touches the network."""
import contextlib
import gzip
import http.server
import io
import json
import os
import subprocess
import sys
import tempfile
import threading
import time
import unittest
import unittest.mock
from pathlib import Path

HERE = Path(__file__).resolve().parent
SCRATCH = tempfile.mkdtemp(prefix="firsthand-test-")
os.environ["FIRSTHAND_LIBRARY"] = SCRATCH + "/posts.db"
sys.path.insert(0, str(HERE.parent))
from tools import boards, library, lists, pages, story, usenet, web  # noqa: E402
from tools import print as printed  # noqa: E402

MBOX = b"""From 123456789
X-Google-Thread: 10f0fe,348f5949b16bc29b
From: Ada Example <ada@example.com>
Subject: The long ring
Date: Tue, 14 May 96 12:55:10 +1000
Message-ID: <1@example.com>

We had a general ring for fires.
Call me on 555-123-4567 or ada@example.com

From the farm we could see the smoke.

From -5
X-Google-Thread: 10f0fe,348f5949b16bc29b
From: bob@example.org
Subject: Re: The long ring
Date: 15 May 1996 01:00:00 GMT
References: <1@example.com>
Message-ID: <2@example.org>
Content-Transfer-Encoding: quoted-printable

> We had a general ring for fires.
Ours was five shorts=2C and nobody ran.
begin 644 cat.jpg
M_]C_X  02D9)1@ ! 0$ 2 !(  #_X0 6
end
"""


class Usenet(unittest.TestCase):
    def test_messages_dates_links_and_attachments(self):
        got = list(usenet.messages(io.BytesIO(MBOX)))
        self.assertEqual([n for n, _ in got], [123456789, -5])  # "From the farm" doesn't start a message
        self.assertEqual(usenet.when({"date": "Tue, 14 May 96 12:55:10 +1000"}), "1996-05-14 02:55")
        self.assertEqual(usenet.when({"date": "nonsense"}), "")
        self.assertEqual(usenet.link(0x348F5949B16BC29B), "NI9ZSbFrwps")
        body = usenet.text({"content-transfer-encoding": "quoted-printable"}, got[1][1].partition(b"\n\n")[2])
        self.assertIn("five shorts, and nobody ran", body)
        self.assertNotIn("M_]C", body)

    def test_a_subject_that_is_wrongly_encoded_does_not_stop_the_group(self):
        # One such header in alt.radio.broadcasting ended the collection of all 55,000 messages.
        self.assertEqual(usenet.words("=?utf-8?b?Q?= school closings"), "=?utf-8?b?Q?= school closings")
        self.assertEqual(usenet.words("=?iso-8859-1?q?caf=E9?="), "café")

    def test_a_group_too_big_for_the_disk_is_not_started(self):
        def download(url, into, starting):
            starting(10 ** 15)
        with unittest.mock.patch.object(web, "download", download), self.assertRaises(SystemExit) as stopped:
            usenet.load(None, "made.up", "usenet-made", "made.up.mbox.zip", lambda s: None)
        self.assertIn("Nothing was fetched", str(stopped.exception))

    def test_picture_and_sex_groups_are_refused(self):
        for g in ("alt.binaries.pictures.cats", "alt.sex.stories", "alt.fan.pictures.preteen"):
            with self.assertRaises(SystemExit):
                usenet.get(g)

    def test_the_list_we_ship_names_no_group_we_refuse(self):
        self.assertEqual([l for l in (library.HERE / "newsgroups.txt").read_text().splitlines() if usenet.NEVER.search(l.split()[0])], [])

    def test_groups_for_personals_the_young_and_abuse_are_refused(self):
        for g in ("alt.fetish.x", "alt.nudism.moderated", "rec.nudist", "soc.bondage.x", "x.swingers", "x.personals", "x.gayteen", "alt.teens.penpals.x", "alt.teens.girls", "k12.chat.junior", "alt.idiot.made-up.name"):
            with self.subTest(g), self.assertRaises(SystemExit):
                usenet.get(g)

    def test_ordinary_groups_are_not(self):
        for g in ("alt.support.sleep-disorder", "alt.music.neil-young", "alt.music.beach-boys", "alt.hobbies.boyscouts", "alt.music.spice-girls", "alt.recovery.adult-children", "alt.support.rape-survivors",
                  "alt.support.depression.teens", "alt.parents-teens", "uk.local.essex", "uk.local.middlesex", "alt.sports.soccer.middlesbrough", "alt.parenting.spanking", "alt.music.swing", "alt.tv.fifteen", "alt.teenbeat.records",
                  "misc.kids", "alt.pets.parrots.cockatoo", "alt.movies.hitchcock", "alt.barney.dinosaur.die.die.die", "alt.folklore.kooks", "k12.chat.teacher", "no.fag.jus", "uk.local.scunthorpe", "soc.religion.christian.youth-work"):
            self.assertFalse(usenet.NEVER.search(g), g)


class Library(unittest.TestCase):
    def test_names_and_addresses_are_not_kept_and_quotes_are_not_searched(self):
        a = library.Adder("made.up", "test")
        a.add("I live at the lake. Mail ada@example.com or call 555-123-4567", "http://x/1", "1996-05-14 02:55", "ada@example.com", "The long ring", key="1")
        a.add("> I live at the lake.\nSo do I.", "http://x/2", "1996-05-15 02:55", "bob", "Re: The long ring", key="2")
        a.add("again", "http://x/1", key="1")
        a.state("done")
        self.assertEqual((a.seen, a.new), (3, 2))
        db = library.connect()
        self.assertNotIn("example.com", str(db.execute("select * from posts").fetchall()))
        self.assertNotIn("4567", str(db.execute("select * from posts").fetchall()))
        self.assertEqual(db.execute("select url from words join posts on n = words.rowid where words match 'lake'").fetchall(), [("http://x/1",)])


    def test_a_crosspost_belongs_to_every_group_it_was_sent_to(self):
        for g in ("cross.one", "cross.two"):
            a = library.Adder(g, "test")
            a.add("the same message", "http://x/5", key="5", network="usenet", author="ada")
            a.state("done")
        got = library.connect().execute("select count(*), count(distinct key), count(distinct who) from posts where place like 'cross.%'").fetchone()
        self.assertEqual(got, (2, 1, 1))

    def test_a_library_from_an_earlier_firsthand_is_not_added_to(self):
        # Collecting a group again after an upgrade once doubled it: 222 messages from 1998 became 444.
        old = SCRATCH + "/old.db"
        db = library.sqlite3.connect(old)
        db.executescript("create table posts (n integer primary key, place text, thread text, parent text, key text, date text, who text, title text, body text, url text, unique(place, key));")
        db.close()
        with unittest.mock.patch.object(library, "FILE", Path(old)), self.assertRaises(SystemExit) as stopped:
            library.Adder("made.up")
        self.assertIn("collect again", str(stopped.exception))

    def test_japanese_is_found_inside_a_sentence(self):
        # A reporter with 14 collected messages about 感想戦 was told "Nothing": a sentence with no spaces was indexed as one long word.
        a = library.Adder("shogi.board", "test")
        a.add("ネット将棋では感想戦をする人は\nほとんどいないと思います。", "http://shogi/1", "2003-12-01 10:00", "member", "質問")
        a.add("対局が終わったらすぐ去ります。", "http://shogi/2", "2003-12-02 10:00", "other", "Re: 質問")
        a.state("done")
        run = lambda *words: subprocess.run([sys.executable, str(HERE.parent / "firsthand"), "search", *words, "--place", "shogi.board"], capture_output=True, text=True).stdout
        self.assertIn("1 message in 1 place, 1 writer label", run("感想戦"))
        self.assertIn("では感想戦をする人は", run("感想戦"))  # shown where the word is
        self.assertIn("1 message in 1 place, 1 writer label", run("将棋 AND 感想戦 NOT 対局"))
        self.assertIn("Nothing", run("戦感想"))  # the same characters in another order are another word

    def test_a_library_indexed_the_old_way_is_read_again_and_keeps_its_messages(self):
        old = SCRATCH + "/edition3.db"
        db = library.sqlite3.connect(old)
        db.executescript(library.SHAPE)
        db.execute("insert into secret values ('salt')")
        db.execute("insert into posts(n,place,thread,parent,key,date,who,title,body,url) values (1,'p','t','','k','2003-12-01','w','','誰も感想戦をしない。','http://shogi/3')")
        db.execute("insert into words(rowid,title,body) values (1,'','誰も感想戦をしない。')")
        db.execute("pragma user_version = 3")
        db.commit()
        db.close()
        with unittest.mock.patch.object(library, "FILE", Path(old)), contextlib.redirect_stderr(io.StringIO()) as said:
            db = library.connect()
            self.assertEqual(db.execute("select url from posts where n in (select rowid from words where words match ?)", (library.asked("感想戦"),)).fetchall(), [("http://shogi/3",)])
            self.assertEqual(db.execute("select count(*), max(who) from posts").fetchone(), (1, "w"))
            library.Adder("p").state("done")  # and it can be added to
        self.assertIn("once", said.getvalue())

    def test_until_a_year_takes_in_that_year(self):
        # A reporter who asked for --until 1999 lost the whole of 1999, and --since 1999 --until 1999 found nothing in a library with a thousand messages from that February.
        a = library.Adder("tech.list", "test")
        for when in ("1998-11-30 09:00", "1999-02-05 17:12", "1999-12-31 23:59", "2000-01-01 00:00", ""):
            a.add("most old uprights are in the two to five hundred range", "http://tech/" + when[:10], when, "tuner" + when[:7])
        a.state("done")
        run = lambda *words: subprocess.run([sys.executable, str(HERE.parent / "firsthand"), "search", "uprights", "--place", "tech.list", "--count", *words], capture_output=True, text=True).stdout
        self.assertIn("3 messages", run("--until", "1999"))
        self.assertIn("2 messages", run("--since", "1999", "--until", "1999"))
        self.assertIn("2 messages", run("--until", "1999-02"))
        self.assertIn("1 message", run("--since", "1999-02-05", "--until", "1999-02-05"))
        self.assertIn("1 message", run("--until", "1998"))

    def test_people_are_not_confused_and_the_unknown_are_not_counted_as_one_person(self):
        a = library.Adder("crowd", "test")
        a.salt = "audit"  # with labels seven characters long, these two members of one board were the same person
        self.assertNotEqual(a.person("member28694", "forum"), a.person("member33709", "forum"))
        for i, who in enumerate(("ada", "", "")):
            a.add("the siren went", f"http://crowd/{i}", author=who)
        a.state("done")
        r = subprocess.run([sys.executable, str(HERE.parent / "firsthand"), "search", "siren", "--place", "crowd", "--count"], capture_output=True, text=True)
        self.assertIn("3 messages in 1 place, 1 writer label (2 without a known writer)", r.stdout)

    def test_several_passages_from_one_address_are_all_kept(self):
        f = Path(SCRATCH) / "found.jsonl"
        f.write_text("\n".join(json.dumps(dict(body=b, url="http://paper/1941")) for b in ("seven short rings", "one long ring", "seven short rings")))
        lists.add_file(f, "papers", say=lambda s: None)
        lists.add_file(f, "papers", say=lambda s: None)  # and adding the file again adds nothing
        self.assertEqual(library.connect().execute("select count(*) from posts where place = 'papers'").fetchone()[0], 2)
        d = Path(SCRATCH) / "passages"
        d.mkdir()
        (d / "story.md").write_text("The paper said [“one long ring”](http://paper/1941) after [“seven short rings”](http://paper/1941).")
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertTrue(story.check(str(d)))

    def test_a_whole_month_of_a_list_is_not_one_persons_words(self):
        a = library.Adder("list.example/pipermail/talk", "test")
        for who, said in (("ada", "the siren never worked"), ("bob", "it worked every time")):
            a.add(said, f"http://list.example/pipermail/talk/2001-May.txt#{library.opaque(who)}", "2001-05-01 10:00", who, "Sirens", key=who)
        a.state("done")
        d = Path(SCRATCH) / "month"
        d.mkdir()
        (d / "story.md").write_text("One of them said [“it worked every time”](http://list.example/pipermail/talk/2001-May.txt).")
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertFalse(story.check(str(d)))
        self.assertIn("2 messages by 2 people", out.getvalue())
        # And read as a page, such a file gives the words without the lines that say who wrote them.
        month = b"From ada at example.com  Tue May  1 10:00:00 2001\nFrom: ada at example.com (Ada Example)\nDate: Tue, 1 May 2001 10:00:00 +0000\nSubject: Sirens\n\nthe siren never worked\n"
        with unittest.mock.patch.object(web, "get_bytes", lambda u: month):
            title, text = pages.read("http://list.example/pipermail/talk/2001-May.txt")
        self.assertIn("the siren never worked", text)
        self.assertNotIn("Ada", text)

    def test_print_keeps_numbers_apart_and_does_not_date_a_book_by_its_title(self):
        def reply(url, **_):
            n = 127 if "127" in url else 128
            return json.dumps({"response": {"body": {"hits": {"total": 1, "hits": [{"fields": {"identifier": "catalog", "title": "History since 1776"}, "highlight": {"text": [f"Singer {n} instructions"]}}]}}}})
        with unittest.mock.patch.object(web, "get", reply):
            for n in (127, 128):
                printed.search(f'"Singer {n}"', 1, say=lambda s: None)
        got = library.connect().execute("select date, body, url from posts where place = ? order by n", (printed.PLACE,)).fetchall()
        self.assertEqual([(d, b) for d, b, _ in got], [("", "Singer 127 instructions"), ("", "Singer 128 instructions")])
        self.assertNotEqual(got[0][2], got[1][2])
        issue = json.dumps({"response": {"body": {"hits": {"total": 1, "hits": [{"fields": {"identifier": "sim_telephony_1925-04-25_88_17", "title": "Telephony 1925-04-25: Vol 88 Iss 17"}, "highlight": {"text": ["a general ring"]}}]}}}})
        with unittest.mock.patch.object(web, "get", lambda url, **_: issue):
            printed.search('"general ring"', 1, say=lambda s: None)
        self.assertEqual(library.connect().execute("select date from posts where body = 'a general ring'").fetchone()[0], "1925-04-25")

    def test_phone_numbers(self):
        for n in ("(202)555-0123", "202-555-0123", "+442079460123", "+44 20 7946 0123", "1-800-555-0123"):
            self.assertEqual(library.mask(f"call {n} now"), "call [phone] now")
        for n in ("in 1998-2004", "part 5503-8841", "sim_telephony_1947-05-17_132_20", "ISBN 0-306-40615-2", "1,234,567,890"):
            self.assertEqual(library.mask(n), n)


class Command(unittest.TestCase):
    def test_several_places_are_collected_side_by_side(self):
        r = subprocess.run([sys.executable, str(HERE.parent / "firsthand"), "get", "nonsense", "more-nonsense"], capture_output=True, text=True)
        self.assertEqual(r.stdout.count("don't know what that is"), 2)
        self.assertIn("Not collected: nonsense, more-nonsense", r.stderr)


class Boards(unittest.TestCase):
    PAGE = '''<title>Felt pads</title><link rel="next" href="showthread.php?t=9&amp;page=2">
      <div id="post100"><a class="bigusername" href="/u">Ada</a> 25/12/2009 <div id="post_message_100">Throw it <b>away</b>.</div></div>
      <div id="post101"><a class="bigusername" href="/u">Bob</a> 03/04/2010 <div id="post_message_101"><blockquote>Throw it away.</blockquote>Don't!</div></div>'''

    def test_a_page_of_messages(self):
        kind, got = boards.messages(self.PAGE, "http://b/showthread.php?t=9")
        self.assertEqual(kind, "vBulletin")
        self.assertEqual([(g[1], g[2], g[3]) for g in got], [("Ada", "2009-12-25", "Throw it away."), ("Bob", "2010-04-03", "> Throw it away.\nDon't!")])
        self.assertEqual(boards.next_page(self.PAGE, "http://b/showthread.php?t=9"), "http://b/showthread.php?t=9&page=2")

    def test_old_quote_boxes_are_somebody_elses_words(self):
        for box in ('<div>Quote:</div><table><tr><td>Originally Posted by <strong>Ada</strong><br>Throw it away.</td></tr></table>',
                    '<div><label>Quote:</label></div> <div class="panel"><div>Originally Posted by <strong>Ada</strong> <a href="x">go</a></div><div>Throw it away.</div></div>',
                    '<div class="smallfont">Quote:</div>\n<table><tr>\n<td class="alt2">\n<i>Originally posted by Ada </i><br />\n<b>Throw it away.</b>\n</td></tr></table>',
                    '<div>Quote:</div><table><tr><td><i>Originally posted by Ada </i><br />' + "It was a long story. " * 30 + '<br><b>Throw it away.</b></td></tr></table>'):
            said = boards.text(box + "Don't!", quotes=True)
            self.assertEqual(library.own(said).strip(), "Don't!")
            self.assertIn("> Throw it away.", said)
            self.assertNotIn("Ada", said)

    def test_a_time_with_its_distance_from_utc_is_kept_as_utc(self):
        self.assertEqual(boards.when('<time datetime="2020-01-01T00:30:00+02:00">'), "2019-12-31 22:30")
        self.assertEqual(boards.when('<time datetime="2020-01-01T00:30:00-0530">'), "2020-01-01 06:00")
        self.assertEqual(boards.when('<time datetime="2020-01-01T00:30:00Z">'), "2020-01-01 00:30")

    def test_a_conversation_that_cannot_be_read_is_reported(self):
        def site(url):
            if "/c/" in url:
                return {"topic_list": {"topics": [{"id": 7, "title": "First"}, {"id": 8, "title": "Last"}]}}
            if "/8.json" in url:
                raise web.urllib.error.HTTPError(url, 404, "gone", {}, None)
            return {"title": "First", "post_stream": {"posts": [dict(id=1, post_number=1, created_at="2009-02-01T10:00", cooked="first", username="member")]}}
        said = []
        with unittest.mock.patch.object(web, "get_json", site):
            boards.discourse("https://talk.example/c/air/12", "https://talk.example", said.append)
        self.assertIn("1 of 2 conversations could not be read", said[-1])
        self.assertIn("1 of 2 conversations could not be read", library.connect().execute("select note from places where place like 'talk.example%'").fetchone()[0])

    def test_a_dead_boards_saved_pages_are_all_listed(self):
        # The Archive's list comes in pieces. Reading only the first once made a board with 60,000 saved pages look as if it had none of the one asked for.
        asked = []
        def archive(url, **_):
            asked.append(url)
            if "cdx" in url:
                return "http://old.example/showthread.php?t=1 20050101000000\n\nNEXT\n" if "resumeKey" not in url else "http://old.example/showthread.php?t=10000 20070617144307\n"
            return '<title>Builds</title><div id="post5"><a class="bigusername">Ada</a> 25/12/2001 <div id="post_message_5">build and troubleshoot</div></div>'
        with unittest.mock.patch.object(web, "get", archive), unittest.mock.patch.object(web, "copies_until", lambda u: "20261221"):
            boards.get_archived("http://old.example/", lambda s: None, only=r"t=10000$")
            self.assertEqual(library.connect().execute("select body from posts where place = 'old.example (archived)'").fetchall(), [("build and troubleshoot",)])
            with self.assertRaises(SystemExit) as stopped:
                boards.get_archived("http://old.example/", lambda s: None, only="nothing-like-this")
        self.assertIn("matched against addresses", str(stopped.exception))

    def test_boards_of_the_late_nineties_can_be_read(self):
        # A story was lost to a forum in the reader's own city that had been saved whole, on a kind of board this couldn't read.
        invision = """<!--Begin Msg Number 71--><span class='normalname'><a href='?showuser=9'>Ada</a></span> Отправлено:<br />30.06.2003, 16:26<br />
            <div class='postcolor'>Кто за?</div><!--Begin Msg Number 72--><span class='normalname'>Bo</span> Отправлено: 1 мая 2003, 17:26
            <div class='postcolor'><!--QuoteBegin--Ada+--></span><table><tr><td><b>Цитата</b> (Ada @ 30.06.2003)</td></tr><tr><td><!--QuoteEBegin-->Кто за?<!--QuoteEnd--></td></tr></table><span><!--QuoteEEnd--><br />Я против</div>"""
        kind, got = boards.messages(invision, "http://b.example/index.php?showtopic=5")
        self.assertEqual([(g[0], g[1], g[2], g[3]) for g in got], [("71", "Ada", "2003-06-30", "Кто за?"), ("72", "Bo", "2003-05-01", "> Кто за?\n\nЯ против")])
        later = """<div class='post_block hentry' id='post_id_73'><span itemprop="creator name" class="author vcard">\n\tCy\n</span><abbr class="published" title="2009-10-23T18:17:53+00:00">24.10.2009</abbr>
            <div itemprop="commentText" class='post entry-content '>Later.</div></div>"""
        self.assertEqual([g[:4] for g in boards.messages(later, "http://b.example/index.php?act=ST&t=5")[1]], [("73", "Cy", "2009-10-23 18:17", "Later.")])
        ubb = """<a name="000000"></a><font size="2"><a href="p"><b>Cy</b></a></font> posted <script>w(new Date(2001,9,3,17,18,0))</script><noscript>10-03-2001</noscript>
            <hr size="1" /><font size="2">Glue or screws?</font><hr />Posts: 4<a name="000001"></a><font size="2"><b>Di</b></font> posted 10-04-2001
            <hr size="1" /><font size="2"><blockquote><font size="1">quote:</font><hr /><font size="2">Glue or screws?</font><hr /></blockquote><font size="2">Screws.</font></font><hr />"""
        got = [boards.messages(ubb, f"http://b.example/ubb/ultimatebb.php/topic/1/{t}.html")[1] for t in (7, 8)]
        self.assertEqual([(g[1], g[2], g[3]) for g in got[0]], [("Cy", "2001-10-03", "Glue or screws?"), ("Di", "2001", "> Glue or screws?\nScrews.")])
        self.assertFalse({g[0] for g in got[0]} & {g[0] for g in got[1]})  # it numbers every conversation from nought
        ikonboard = """<!--Begin Msg Number 81--><span id='normalname'>Eve</span><span id='postdetails'>07 авг 2002, 14:12</span><hr><a name="entry81"></a><span id='postcolor'>Тема обыденна.</span>"""
        self.assertEqual([g[:4] for g in boards.messages(ikonboard, "http://b.example/i.cgi?act=ST;f=1;t=2")[1]], [("81", "Eve", "2002-08-07", "Тема обыденна.")])
        vbulletin = """<td width="175"><a name="post91"></a> <font size="2"><b>Flo</b></font><p><font size="1">Registered: Jul 2002</font></td>
            <td width="100%" valign="top"><font size="1"><b></b></font><p><font size="2">Oil it first.</font></p></td><td>10-25-2002 <font>08:20 PM</font></td>"""
        self.assertEqual([g[:4] for g in boards.messages(vbulletin, "http://b.example/showthread.php?threadid=3")[1]], [("91", "Flo", "2002-10-25", "Oil it first.")])
        words = "<p>Пользоваться транслитом не разрешено</p>"
        self.assertEqual({web._guess(words.encode(e)) for e in ("cp1251", "koi8-r", "utf-8")}, {words})  # pages that don't say how they're written

    def test_boards_that_never_numbered_their_messages_can_be_read(self):
        punbb = """<div id="p11" class="blockpost rowodd firstpost"><h2><a href="viewtopic.php?pid=11#p11">2007-10-12 13:07:44</a></h2><div class="postleft"><dl><dt><strong><a href="p">Ada</a></strong></dt>
            <dd>Registered: 2001-11-02</dd></dl></div><div class="postmsg"><p>Wax or oil?</p></div></div>"""
        self.assertEqual([g[:4] for g in boards.messages(punbb, "http://b.example/viewtopic.php?id=5")[1]], [("11", "Ada", "2007-10-12", "Wax or oil?")])
        self.assertEqual(boards.next_page('<a href="viewtopic.php?id=5&amp;p=2">2</a>', "http://b.example/viewtopic.php?id=5"), "http://b.example/viewtopic.php?id=5&p=2")
        wwwboard = """<h1>Re: Sweeping</h1> Posted by <a href="mailto:x">Bo\nPeep</a> on August 06,\n 1999 at 13:34:22: <p> In Reply to: <a href="51.html">Sweeping</a> posted by Ada on
            August 04, 1999 at 00:59:15: <p> : Is it bad luck\n to sweep at night? <p>My mother said so. <ul> <li><a href="1881.html">Re: Sweeping</a> <b>Cy</b> <i>8/07/99</i></ul>"""
        self.assertEqual([g[:4] for g in boards.messages(wwwboard, "http://b.example/board/messages/52.html")[1]], [("52", "Bo Peep", "1999-08-06", "> Is it bad luck to sweep at night?\nMy mother said so.")])
        yabb = "".join(f"""<tr><td>Title: <b>Broom</b><br /> Post by <b>{who}</b> on <b>{day}</b> <hr size="1" /> <span>{said}</span></td></tr>""" for who, day, said in
                       (("Ada", "03/13/03 at 13:51:53", "Behind the door."), ("Bo", "Oct 23<sup>rd</sup>, 2003, 6:45pm", "Upside down."))) + "<tr>"
        got = boards.messages(yabb, "http://b.example/YaBB.pl?action=print;num=7")[1]
        self.assertEqual([g[1:4] for g in got], [("Ada", "2003-03-13", "Behind the door."), ("Bo", "2003-10-23", "Upside down.")])
        ezboard = """<TR BGCOLOR=#F5F5DC><TD NOWRAP width=20%><B><FONT SIZE=2><A HREF=http://b/uada.showPublicProfile?language=EN>Ada</A></FONT></B><FONT>(7/23/00</FONT> 10:02 pm)</TD><TD><B>Salt</B><HR><FONT>Over the shoulder.</FONT></TD></TR>"""
        self.assertEqual([g[1:4] for g in boards.messages(ezboard, "http://b.example/fsalt.showMessage?topicID=10.topic")[1]], [("Ada", "2000-07-23", "Over the shoulder.")])
        saved = {"http://b.example/YaBB.pl?action=print;num=7": yabb, "http://b.example/board/messages/52.html": wwwboard}
        with unittest.mock.patch.object(web, "get", lambda u, **_: "".join(f"{x} 20050101000000\n" for x in saved) if "cdx" in u else next(h for x, h in saved.items() if x.split("/", 3)[3].replace(";", "&") in u)), \
                unittest.mock.patch.object(web, "copies_until", lambda u: "20261221"):
            boards.get_archived("http://b.example/", lambda s: None)
        self.assertEqual(library.connect().execute("select title, count(*) from posts where place = 'b.example (archived)' group by 1 order by 1").fetchall(), [("Broom", 1), ("Re: Broom", 1), ("Re: Sweeping", 1)])

    def test_pages_of_an_old_board_are_one_conversation(self):
        for one, two in (("http://b/index.php?showtopic=5", "http://b/index.php?showtopic=5&st=20"), ("http://b/cgi/ultimatebb.cgi/topic/1/12188.html", "http://b/cgi/ultimatebb.cgi/topic/1/12188/2.html")):
            self.assertEqual(boards.conversation(two), one)
        self.assertEqual(boards.tidy("http://b/index.php?s=abc&showtopic=5&st=20"), "http://b/index.php?showtopic=5&st=20")
        self.assertEqual({boards.tidy(u) for u in ("http://b/index.php?showtopic=5&pid=77&st=20", "http://b/index.php?showtopic=5&st=20", "http://b/index.php?showtopic=5&st=20&pid=9")}, {"http://b/index.php?showtopic=5&st=20"})
        self.assertEqual(boards.tidy("http://b/fsalt.showMessage?topicID=6.topic&index=3"), "http://b/fsalt.showMessage?topicID=6.topic")
        self.assertEqual(boards.tidy("http://b/topic/5-dogs/page__st__20__p__77"), "http://b/topic/5-dogs/page__st__20")
        self.assertEqual(boards.conversation("http://b/topic/5-dogs/page__st__20"), "http://b/topic/5-dogs")
        self.assertEqual(boards.tidy("http://b/viewtopic.php?t=5&st=0&sk=t"), "http://b/viewtopic.php?t=5")

    def test_a_dead_board_nobody_can_read_says_so_early(self):
        rows = "".join(f"http://old.example/showthread.php?t={n} 20050101000000\n" for n in range(1, 60))
        asked = []
        with unittest.mock.patch.object(web, "get", lambda u, **_: rows if "cdx" in u else asked.append(u) or "<p>strange</p>"), unittest.mock.patch.object(web, "copies_until", lambda u: "20261221"):
            with self.assertRaises(SystemExit) as stopped:
                boards.get_archived("http://old.example/", lambda s: None)
        self.assertIn("first twenty", str(stopped.exception))
        self.assertLess(len(asked), 45)

    def test_an_unclear_date_is_left_as_a_year(self):
        self.assertEqual(boards.when("posted 03/04/2010"), "2010")
        self.assertEqual(boards.when("Mar 4th, 2010, 10:15 AM"), "2010-03-04")
        self.assertEqual([boards.when(d) for d in ("7/23/00", "7/3/00", "since 1.2.11", "1/2/03/4")], ["2000-07-23", "2000", "", ""])
        self.assertEqual(boards.when("4 March 1998"), "1998-03-04")
        self.assertEqual(boards.when("25/12/1999"), "1999-12-25")
        self.assertEqual(boards.when("07.05.2003, 08:57"), "2003-05-07")
        self.assertEqual([boards.when(d) for d in ("16 апреля 2003, 13:08", "4 de octubre de 2004", "3. März 2002", "Mar 12 Oct 2004")], ["2003-04-16", "2004-10-04", "2002-03-03", "2004-10-12"])

    def test_next_page_is_not_the_next_conversation(self):
        self.assertIsNone(boards.next_page('<link rel="next" href="/threads/other.12/">', "http://b/threads/this.11/"))


class Pages(unittest.TestCase):
    def test_words_moved_into_a_quotation_have_not_gone(self):
        copies = {"2000": "<p>Paid in full</p>", "2001": "<blockquote>Paid in full</blockquote>", "2002": "<p>Nothing owed</p>"}
        with unittest.mock.patch.object(web, "get_json", lambda u: [["timestamp"]] + [[y + "0101000000"] for y in copies]), \
                unittest.mock.patch.object(web, "get", lambda u: copies[u.split("/web/")[1][:4]]), unittest.mock.patch.object(web, "copies_until", lambda u: "20261221"):
            self.assertEqual([said for _, said, _ in pages.history("https://example.org/", "Paid in full")], [True, True, False])

    def test_reading_only_some_copies_is_said(self):
        told = []
        with unittest.mock.patch.object(web, "get_json", lambda u: [["timestamp"]] + [[f"{y}0101000000"] for y in range(1940, 2021)]), \
                unittest.mock.patch.object(web, "get", lambda u: "words"), unittest.mock.patch.object(web, "copies_until", lambda u: "20261221"):
            self.assertEqual(len(list(pages.history("https://example.org/", "words", say=told.append))), 80)
        self.assertIn("81 different copies", told[0])


    def test_a_page_saved_thousands_of_times_is_followed_to_its_last_copy(self):
        # The list of copies stops at 5,000. For example.com that was September 2021, and the rows said nothing of the five years after.
        def listing(u):
            return [["timestamp"]] + ([[f"{2002 + i // 263:04}0101{i % 263:06}"] for i in range(5000)] if "collapse=digest" in u else [[f"{y}{m:02}01000000"] for y in range(2002, 2027) for m in range(1, 13)])
        said = []
        with unittest.mock.patch.object(web, "get_json", listing), unittest.mock.patch.object(web, "get", lambda u: "words"), unittest.mock.patch.object(web, "copies_until", lambda u: "20261221"):
            rows = list(pages.history("http://x/", "words", say=said.append))
        self.assertEqual(rows[-1][0][:6], "202612")
        self.assertIn("one from each month", said[0])


class Web(unittest.TestCase):
    def test_an_address_with_accents_can_be_asked_for(self):
        self.assertEqual(web.ascii_address("https://fr.example/wiki/Café?q=été"), "https://fr.example/wiki/Caf%C3%A9?q=%C3%A9t%C3%A9")
        self.assertEqual(web.ascii_address("http://bücher.example/a%20b"), "http://xn--bcher-kva.example/a%20b")
        self.assertEqual(web.ascii_address("http://old.example/f.php?t=1&x=[a]~b+c#4"), "http://old.example/f.php?t=1&x=[a]~b+c#4")

    def test_robots(self):
        r = web.parse_robots("User-agent: *\nDisallow: /search\nAllow: /search/about\n\nUser-agent: other\nDisallow: /")
        self.assertTrue(web.permitted(r, "/threads/1"))
        self.assertFalse(web.permitted(r, "/search?q=x"))
        self.assertTrue(web.permitted(r, "/search/about"))
        self.assertFalse(web.permitted(web.parse_robots("User-agent: *\nDisallow: /privé/"), "/priv%C3%A9/1"))
        r = web.parse_robots("User-agent: *\nDisallow:\n\nUser-agent: Claude-User\nUser-agent: GPTBot\nDisallow: /")
        self.assertFalse(web.permitted(r, "/threads/1"))  # it has said no to agents reading on someone's behalf

    def test_open_to_everyone_but_the_agents_people_send_is_a_no(self):
        rules = web.parse_robots("User-agent: *\nAllow: /\n\nUser-agent: Claude-User\nDisallow: /\n")
        self.assertFalse(web.permitted(rules, "/thread/1"))

    def test_old_pages_in_other_alphabets_are_read_as_written(self):
        ja, page = "終局後、すぐに去らないで感想戦をお願いしますと言えば、応じてくれる人もいます。", "<html><body><p>%s</p></body></html>"
        # A 2000 page that doesn't say how it's written, and a 1999 one that says it in a name only browsers know: both came out as rows of question marks.
        self.assertIn(ja, web._text((page % ja).encode("cp932"), None, "u"))
        self.assertIn(ja, web._text((page % ja).encode("euc_jp"), None, "u"))
        self.assertIn(ja, web._text(('<meta http-equiv="Content-Type" content="text/html; charset=x-sjis">' + ja).encode("cp932"), None, "u"))
        self.assertIn("①" + ja, web._text(("①" + ja).encode("cp932"), "shift_jis", "u"))  # a character Shift_JIS proper hasn't got, and every Japanese page used
        for words, written in (("我们这个论坛已经开了十年，大家都是在这里认识的，后来很多人都结婚了。", "gbk"), ("我們這個論壇已經開了十年，大家都是在這裡認識的，後來很多人都結婚了。", "big5"),
                               ("우리는 그 게시판에서 처음 만났습니다. 나중에 결혼한 사람도 있습니다.", "euc_kr"), ("Meus pais se conheceram numa comunidade chamada “Eu odeio acordar cedo”. Não era estranho.", "cp1252")):
            self.assertIn(words, web._text((page % words).encode(written), None, "u"), written)
        mostly = ("Não era estranho: muita gente começou a namorar assim, e vários se casaram. " * 3).encode("utf-8") + b"caf\xe9"
        self.assertIn("vários se casaram. caf\ufffd", web._text(mostly, None, "u"))  # UTF-8 with one broken character is still UTF-8

    def test_an_archive_that_invites_programs_is_not_refused_for_turning_crawlers_away(self):
        # Common Crawl's robots.txt says "Disallow: /" and, above it, that this doesn't mean its index or its data.
        self.assertTrue(web.permitted(web._rules("https://index.commoncrawl.org"), "/CC-MAIN-2019-13-index?url=example.com/*"))


class Fetching(unittest.TestCase):
    """Against a small server on this computer."""

    def setUp(self):
        seen, asked, failing = self.seen, self.asked, self.failing = [], [], [0]

        class H(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                seen.append((time.time(), self.path))
                asked.append(self.headers.get("Range"))
                moved = {"/open": "/private/"}.get(self.path)
                self.send_response(503 if self.path == "/robots.txt" and len(seen) <= failing[0] else 302 if moved else 200)
                if moved:
                    self.send_header("Location", moved)
                if self.path == "/dropped" and [p for _, p in seen].count("/dropped") < 3:
                    self.send_header("Content-Length", "500")  # and then sends five
                self.end_headers()
                if self.path == "/archive":  # a list's front address that answers with every month it ever had
                    for _ in range(40):
                        self.wfile.write(b"x" * 100_000)
                    return
                packed = {"/packed": gzip.compress(bytes(4_000_000)), "/parts": gzip.compress(b"hel") + gzip.compress(b"lo")}.get(self.path)
                self.wfile.write(packed or (b"User-agent: *\nDisallow: /private/\nDisallow: /f?no=1\n" if self.path == "/robots.txt" else b"hello"))

            def log_message(self, *a):
                pass
        self.server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.at = f"http://127.0.0.1:{self.server.server_port}"
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)

    def test_a_forbidden_page_is_not_reached_by_being_sent_there_or_by_downloading(self):
        with self.assertRaises(web.Blocked):
            web.get(self.at + "/open")
        with self.assertRaises(web.Blocked):
            web.download(self.at + "/f?no=1", Path(SCRATCH) / "f")
        self.assertNotIn("/private/", [p for _, p in self.seen])

    def test_a_robots_file_that_fails_once_has_not_said_no(self):
        # The Internet Archive's failed for a moment, and for the rest of that night's collecting the whole archive "asked programs to stay out".
        self.failing[0] = 1
        with unittest.mock.patch.object(web.time, "sleep", lambda s: None):
            self.assertEqual(web.get(self.at + "/a"), "hello")
            self.failing[0] = 99
            web._robots.clear()
            with self.assertRaises(web.Unsure) as stopped:
                web.get(self.at + "/a")
        self.assertIn("hasn't refused", str(stopped.exception))
        self.assertNotIsInstance(stopped.exception, web.Blocked)
        self.assertEqual([p for _, p in self.seen].count("/a"), 1)  # and while it can't say, the page isn't asked for
        self.assertEqual(web.copies_until(self.at + "/a"), time.strftime("%Y%m%d", time.gmtime(time.time() - 365 * 86400)))

    def test_a_whole_archive_in_one_answer_is_refused_before_it_fills_the_memory(self):
        # A mailing list's front address sent 1.1 GB in one answer; read as a page it took 6.6 GB, and the computer ended the reporter's program.
        with unittest.mock.patch.object(web, "BIG", 1_000_000), unittest.mock.patch.object(web.time, "sleep", lambda s: None):
            for path in ("/archive", "/packed"):  # and a small answer that unpacks to a large one
                with self.assertRaises(web.TooBig) as stopped:
                    web.get(self.at + path)
                self.assertIn("web.download", str(stopped.exception))
                self.assertEqual([p for _, p in self.seen].count(path), 1)  # asking again would fetch it all again
            self.assertEqual(web.get(self.at + "/a"), "hello")
            self.assertEqual(web.get(self.at + "/parts"), "hello")  # several compressed parts end to end are one page
        self.assertNotIsInstance(stopped.exception, OSError)

    def test_a_page_cut_off_part_way_is_asked_for_again(self):
        with unittest.mock.patch.object(web.time, "sleep", lambda s: None):
            self.assertEqual(web.get(self.at + "/dropped"), "hello")
        self.assertEqual([p for _, p in self.seen].count("/dropped"), 3)

    def test_part_of_a_large_file(self):
        self.assertEqual(web.piece(self.at + "/big", 100, 50), b"hello")
        self.assertEqual(self.asked[-1], "bytes=100-149")

    def test_requests_wait_their_turn(self):
        web.get(self.at + "/a")
        web.download(self.at + "/b", Path(SCRATCH) / "b")
        times = [t for t, p in self.seen if p != "/robots.txt"]
        self.assertGreater(times[1] - times[0], 1)


class Story(unittest.TestCase):
    def check(self, words):
        d = Path(tempfile.mkdtemp(dir=SCRATCH))
        (d / "story.md").write_text(words)
        (d / "messages.json").write_text(json.dumps({"http://x/9": dict(place="p", date="1996-05-14", title="", body="One very long ring,\nabout three turns of the crank."), "http://x/8": dict(place="p", date="1997-01-01", title="", body="Nobody came to the fire."),
                                                        "http://x/7": dict(place="p", date="2003-12-01", title="", body="終局後、すぐに去らないで\n感想戦をお願いします。 Personne ne reste.")}))
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            ok = story.check(str(d))
            story.show(str(d), browser=False)
        self.assertIn("three turns of the crank", (d / "story.html").read_text())
        return ok, out.getvalue()

    def test_quotations(self):
        self.assertTrue(self.check("“One very long ring… three turns of the crank,” [he wrote](http://x/9). [Someone else](http://x/8) agreed.")[0])
        self.assertFalse(self.check("[“three turns”](http://x/8) and [another](http://x/9)")[0])  # real words, wrong person
        self.assertFalse(self.check("> Nobody came to the fire. — We shut it down.\n\n[a](http://x/8) [b](http://x/9)")[0])
        self.assertTrue(self.check("> Nobody came to the fire.\n> — [a neighbour](http://x/8)\n\n[b](http://x/9)")[0])
        self.assertFalse(self.check("“One very short ring, about three turns” [he wrote](http://x/9). [Someone else](http://x/8) agreed.")[0])
        ok, said = self.check("“Nobody came to the fire,” [he wrote](http://x/9).\n\n[Another](http://x/8).")
        self.assertFalse(ok)
        self.assertIn("is in http://x/8", said)
        # A quotation that begins like a real one and goes on to say more is a different quotation.
        self.assertFalse(self.check("[“three turns of the crank”](http://x/9) became “three turns of the crank woke the whole valley”. [b](http://x/8)")[0])

    def test_quotation_marks_of_other_languages(self):
        # A story about Japanese players quoted them in 「」, and none of those quotations was checked.
        ok, said = self.check("[A beginner was told 「すぐに去らないで感想戦をお願いします」](http://x/7) and [a Frenchman wrote « personne ne reste »](http://x/7), and they call it 「感想戦」. [c](http://x/9)")
        self.assertTrue(ok)
        self.assertIn("3 quotations are word for word", said)
        self.assertFalse(self.check("[A beginner was told 「すぐに去って感想戦をお願いします」](http://x/7). [c](http://x/9)")[0])
        self.assertFalse(self.check("[„niemand bleibt“](http://x/7) [c](http://x/9)")[0])

    def test_a_paragraph_resting_on_nothing_is_pointed_out(self):
        self.assertIn("Everybody knew this", self.check("[a](http://x/9) [b](http://x/8)\n\nEverybody knew this in 1941.")[1])


if __name__ == "__main__":
    unittest.main()
