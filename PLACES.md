# Where people talked

What's out there, how to get it, and what's wrong with it. Checked in December 2026. When you learn something about a place that the next reporter should know, add it here.

## Whole archives you can take home

**Usenet, 1981 to about 2013.** The largest record there is of ordinary people talking at length, and search engines barely touch it. `./firsthand places WORDS` finds groups, `./firsthand get misc.rural` takes one whole: 200,000 messages in a few minutes, about 600 MB on disk. Each has a link that opens.
- Look past the obvious group. `misc.rural`, `alt.folklore.urban`, `rec.antiques`, `soc.genealogy.*`, `alt.folklore.computers` and the country groups (`nz.general`, `can.*`, `aus.*`, `uk.*`, `de.*`, `fr.*`) are full of people remembering things.
- **The biggest groups are cut off.** The archive kept only the newest 500 MB of each, so `alt.folklore.computers` begins in 2006. `get` fills in what it can from a second collection that starts in 2003, and `library` shows how many messages there are for each year. A thin year is usually a hole. Smaller groups are whole, so for the 1990s look for the small, dull neighbour of the famous group.
- Thin everywhere before 1995 and after 2008. Some groups are missing altogether, `comp.dcom.telecom` among them. From about 2005 many are half spam. Dates come from the sender's own clock.
- Mostly North American men with technical jobs. If your story isn't about them, look elsewhere too.
- **Russian groups (`fido7.*`, `relcom.*`, `soc.culture.russian`):** in the Archive's copy nearly every Cyrillic letter sent before about 2005 is a U+FFFD mark. You can count those messages but not read them, and a search for Russian words finds almost nothing, which isn't silence. Only what was typed in Latin letters survives. `lists.debian.org` has debian-russian undamaged; `foren.germany.ru`, `linux.org.ru` and `diesel.elcat.kg` answered programs (December 2026).

**Mailing lists.** Slower, more expert, often still going, back to the 1990s. Give `get` the page that lists a list's months: `https://HOST/pipermail/LIST/`, or `https://lists.gnu.org/archive/mbox/LIST/`. Trades, hobbies, ham radio, libraries, museums and churches all had one.

**Hacker News,** 2006 to now: `./firsthand get 'hn:"party line"'` brings every message with those words. To keep the whole conversation around a hit, take the number from its `news.ycombinator.com/item?id=…` link and run `./firsthand get hn:thread:NUMBER`. This follows the story and every readable reply, including replies with none of the search words; you can start from a story or a comment link.

**Stack Exchange:** `./firsthand get 'stackexchange:diy/felt washer'` brings questions and all their answers. Good for what people were told to do, and when.

**2channel, Japan, 1999 to now.** Its own archive lets programs in: `https://kako.5ch.io/BOARD/` lists a board's old conversations with their titles, and each opens at `https://kako.5ch.io/test/read.cgi/BOARD/NUMBER/`. About eight seconds a page, and many long conversations answer with an error; `mimizun.com/log/2ch/BOARD/NUMBER/` has the same ones up to 2012, slowly. There is no reader for it here, so write one. `search` finds Japanese, Chinese and Korean words wherever they stand in a sentence.

**Orkut, Brazil, 2004–2014.** The public community archive is gone, but the Internet Archive saved parts of `orkut.google.com`. Look for `l-LETTER.html` directories and `cID-f.html` topic lists. In the Archive index, look under the prefix `orkut.google.com/cID-t`. Each topic has its own page and each reply has a separate page with `-r` in its address. Count distinct addresses, check the dates inside and distinguish replies from topics. A community that went private before the archive was made may be missing entirely, even if millions belonged to it.

**Kaskus, Indonesia.** Old Internet Archive copies of `/thread/ID` can hold twenty replies per page, with long stretches missing. In one investigation only 16 of about 138 pages survived. A modern page can return a success code and menus without a single post. Check for the actual words. The live site has turned programs away, and its replies API was closed to them in December 2026. Stick to historical copies.

**Nairaland, Nigeria, 2005 to now.** Refuses programs and page readers alike (403, December 2026). Smaller Nigerian places that do answer: the comments on tech.africa (from 2004), TechCabal's interview series, and Blogspot blogs. `soc.culture.nigeria` is thin and mostly spam after 2002.

**Bulletin boards before the web:** http://www.textfiles.com/messages/, and FidoNet collections on archive.org (search there for `fidonet`).

## Boards

This is where hobbies, illnesses, trades and cars are discussed, from about 2000 to today. Find them with a web search for the subject and "forum". Then `./firsthand get URL`:
- a section's address collects every conversation in it, about 3,000 pages an hour. It says how long that will take. `--only 'felt|wick'` reads just the conversations whose titles match, which on a big board is the way to start.
- a conversation's address collects that one.
- `--archived` reads a dead board from the Internet Archive's copies, slowly. Expect holes. It's the least-read record there is: search engines dropped these boards when they closed, and every country and trade had some.

Boards from before anybody's search engine: the Internet Archive has the 2013 Big-Boards ranking, a page listing 2,203 forums by subject (`rankings.big-boards.com/?p=all`), and the old DMOZ directory, where every hobby had a "Chats and Forums" page. The best conversations are often named inside other conversations, and the best of all are the ones that have been running for ten years.

It knows XenForo, phpBB, PunBB, vBulletin (from version 2), SMF, Invision and Ikonboard (back to 2002), UBB and Discourse, and in the Archive also WWWBoard (1996 on), ezboard and YaBB's printed pages. Many boards turn programs away, and that's their right: use another. Reddit, Facebook, Quora and Discord all say no to programs.

## Print

`./firsthand print '"general ring" "party line"'` searches inside the Internet Archive's scanned books, trade magazines, manuals, newsletters, yearbooks and town histories. It shows only passages, but it finds memoirs and trade journals nobody has indexed. This is often the best check on what people say they remember, because it was written by people who had never met them. Use exact phrases, and try the trade's own words. `--since` and `--until` leave out anything undated. The scanning makes mistakes.

**Newspapers.** Papers Past (New Zealand, some titles to 1989), Trove (Australia), Chronicling America (United States), Gallica (France), Delpher (Netherlands). They mostly turn this program away, so there's no collecting them, but your own web search and page reader can often open an article. New Zealand's has a door for programs: `https://api.digitalnz.org/records.json?text=…&per_page=100` gives the whole text of Papers Past articles, though only up to 1945 and not every title, so say which papers and years you could not search. For anything that happened before 1990 they can settle in one line what a hundred memories can't: the notice, the rule, the date. Follow a thing forward through them until it stops, not just back to where it starts.

## Records to check a memory against

All open to programs, with no key. Fetch what you need with a short program and `add` it, so it sits beside what people said.
- **Cars:** `https://api.nhtsa.gov/complaints/complaintsByVehicle?make=honda&model=cr-v&modelYear=2017`, drivers' complaints in their own words with dates.
- **Medical devices, drugs and food:** `https://api.fda.gov/device/event.json?search=…&count=date_received`, also `/drug/event` and `/food/event`. Anyone can file a report, and nobody has checked it.
- **Banks and lenders:** every complaint in one file, `https://files.consumerfinance.gov/ccdb/complaints.csv.zip` (large).
- **Old copies of a page:** `./firsthand history URL "phrase"` finds when it began or stopped saying something. The Internet Archive's index, `https://web.archive.org/cdx/search/cdx?url=example.com/*&output=txt&limit=50`, lists every address it saved on a site. A site that seems to be missing may be there under the address it had then (Booking.com isn't in the Archive; `bookings.org`, its name until 2008, is).
- **The web as it was, in bulk:** Common Crawl, 2008 to now, for counting a phrase across thousands of pages in different years. `web.get("https://index.commoncrawl.org/CC-MAIN-2019-13-index?url=example.com/*&output=json")` lists what one crawl saved, a JSON object a line (`https://index.commoncrawl.org/collinfo.json` names every crawl). Each line gives a `filename`, `offset` and `length`: `web.piece("https://data.commoncrawl.org/" + filename, offset, length)` is that one page as it was fetched, headers first. That query service is often overloaded (a 504, or a minute of nothing). The index is also in plain files, which answer when it doesn't: `web.download` a crawl's `https://data.commoncrawl.org/cc-index/collections/CC-MAIN-2018-17/indexes/cluster.idx` (150 MB, sorted, one line for every 3,000 addresses, each written backwards: `com,example)/forum/…`), find the line just before yours, and `web.piece` the `cdx-….gz` file, offset and length it names to get those 3,000 index lines, yours among them. Nobody can open a Common Crawl page in a browser, and a link to its index shows a reader nothing: link the Internet Archive's copy of the same address where it has one from about then, and where it hasn't, say in the story which crawl the words are from and that only a program can read them.
- **Holiday lets:** Inside Airbnb, https://insideairbnb.com/get-the-data/, whole cities of listings with their descriptions.
- **Wikipedia talk pages and edit histories:** who argued about it, and when it changed.
- **News since 2017:** `https://api.gdeltproject.org/api/v2/doc/doc?query=…&mode=artlist&format=json`, one request every five seconds.

## When nothing here fits

Write a program. Put it in the story's folder, have it print one JSON object a line, and `./firsthand add found.jsonl --as "name of the place"`:

```
{"body": "what they wrote", "url": "where it is", "date": "2004-05-10 21:30", "author": "anything that tells people apart", "title": "", "thread": "same for a whole conversation"}
```

`from tools import web` gives you `web.get(url)`, `web.get_json(url)`, `web.download(url, path)` and `web.piece(url, start, length)`. They keep to each site's robots.txt and wait between requests, however many agents are running. Use them in a program that reads ten thousand pages too: one that opens its own connections asks too fast, and the Internet Archive and Common Crawl both answer that by refusing everything for a while (Common Crawl for a quarter of an hour), which looks like a run of dropped connections and gets worse if you try again at once. Author names are turned into labels on the way in.

**What not to do.** Don't sign in anywhere. If a site refuses your program, by robots.txt, an error or a "prove you're human" page, stop collecting: don't change the program's name, slow it down to slip past, or read the site through somebody else's copy. Archives are for pages that have gone or changed: the tools won't read a copy less than a year old from a living site that turns programs away. Stay off the dark web, and off groups for pictures, sex or personal ads, for the young to meet, or named to abuse somebody: some of what's stored there is a crime to hold, and `get` refuses them.
