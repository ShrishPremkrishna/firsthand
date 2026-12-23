# What firsthand is

For anyone changing firsthand itself. If the code, the README or the tests disagree with this page, this page wins.

## What it's for

firsthand lets anyone send an agent after a story they can't stop thinking about: reading years of messages on old forums, newsgroups and mailing lists, and checking what turns up against things that have nothing to do with it. That is the slow part of reporting from the internet, and agents, with the programs they write, can do a lot of it.

- You name the story and open the folder in Claude Code or Codex. By the next day it has read more than any person could, and can show you every post its answer rests on.
- The folder is the product: a page or two that tell an agent what this is for, and tools it uses or writes for itself. Not a pipeline that tells it how to think. It has to run with nobody watching.
- It should be clearly better than a plain deep-research prompt. So far, against the same agent without it, offered the same money and time, it has only come out even. That's the work.
- No logging in, no dark web, no contacting people.

## How it works, and why

- **It never collects from a site that says no to programs,** by robots.txt, an error or a "prove you're human" page, and doesn't read such a site through somebody else's copy. The agent's own web search and page reader (Claude's, ChatGPT's) may still open a page there for the one question being asked: they announce themselves and keep their own rules, and it's what the same person's plain prompt would do. One exception, which the tools keep to: the Internet Archive's copies of it more than a year old are history, and are read; a fresher copy would only be a way round the answer. It costs something: a newspaper archive behind a bot check can't be searched whole.
- **The advantage is the reading, and what there is to read.** A plain prompt with web search is already a very good researcher: on one of our test questions it found 1941 newspaper notices in seven minutes. It can't read what search engines don't reach. So firsthand's worth is in whole archives: newsgroups, boards, lists, and the insides of scanned books.
- **`AGENTS.md` and `PLACES.md` are the product.** One says what good reporting is, the other where people talked. Most improvements belong in them.
- **One library, in the plainest shape there is.** One SQLite table of messages that any program can read or add to. Agents write their own programs against it, so the tools here only do what every story needs.
- **Say what's missing.** Every serious mistake in the first version came from not knowing something and not saying so. Tools report gaps, refusals and unread pages where the agent will see them.
- **`check` shows that the words are there and claims nothing else.** The first version had a fact-checker made of two models. It passed a story that was wrong. Judging is for someone who didn't write the story: another agent, then a person.
- **It can be left alone, inside a fence.** `.claude/settings.json` lets commands run without asking because Claude Code's sandbox keeps them from writing outside the folder or reading the rest of the home folder. The sandbox covers commands only, so `blockWritesOutsideWorkingDirectories` does the same for the file tools: without it, allowing `Write` allows it anywhere. (Its twin for reading stops `./firsthand` from starting; reads outside are refused without it.) An agent that reads a hundred thousand strangers' messages will meet some that try to give it orders. `.codex/config.toml` does the same for writing. The two unattended commands in the README are the test: run them from a fresh copy whenever anything here changes.
- **Python's standard library only.** Nothing to install, nothing to break.
- **The shot: the story on one side, the people in it on the other,** in the plain type they wrote in, with every message ever collected drawn as a strip of time across the top.

## How to work on it

- **Remove before you add.** A better sentence in `AGENTS.md` beats a feature, and a rule earns its place only if a real story went wrong without it.
- **Try it as a stranger would.** Clone it somewhere else, ask it something real that you didn't choose to suit it, and compare what comes back with what a plain deep-research prompt gives. Have someone else judge, without knowing which is which.
- **Never commit what was collected,** or a story in progress. `library/` and `stories/` are ignored for that reason. Tests use made-up people.
- **Never delete a folder in one go,** by hand or in code. Remove named files, or move things aside.
- **No plans, handoffs or reviews in this repository.** Git holds the history.

`python3 -m unittest discover tests` checks the readers, the privacy of what's saved, and `check`.
