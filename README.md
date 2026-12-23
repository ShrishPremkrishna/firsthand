# firsthand

Name a story you can't stop thinking about. An agent goes and reads everything.

firsthand is a folder that turns **Claude Code** or **Codex** into an internet reporter: the kind who reads the whole forum, back to 1994, and notices. It collects what people told each other over decades, hundreds of thousands of messages at a time, reads through them, checks what it finds against books, trade magazines and records, and shows you every message its story rests on.

AI built this tool and wrote its example story, and no journalist has checked either.

There's no account, server or AI of its own. The agent is yours, and everything it collects stays on your computer.

## Start

You need a Mac, Linux or WSL2, with [Claude Code](https://claude.com/claude-code) 2.1.314 or later or [Codex](https://developers.openai.com/codex/cli), Git and Python 3.9 or later. A Mac that can clone this has the last two.

```sh
git clone https://github.com/ShrishPremkrishna/firsthand
cd firsthand
claude        # or codex
```

**Know the cost first:** a full story has used $17 to $49 of Claude at list prices, or a large bite of a subscription. A small question can be far cheaper if you say you're short of time: the one we tried, told it had half an hour, took nine minutes and $2. [More on that below](#what-its-for-and-what-it-costs).

It asks whether you trust the folder. Say yes and it won't have to stop for permission every time it reads something: `.claude/settings.json` lets it use the web and write inside this folder. Claude Code runs its commands in a sandbox: they can't open the rest of your home folder or change your files outside this one, and its file tools can't write outside it either. (On Linux that needs `bubblewrap` and `socat` installed.) Codex's fence is weaker: it stops writing outside the folder, but not reading. Start it from a terminal. Some apps that run Claude Code for you start its shell from a file in your home folder, which the sandbox hides; then every command fails with exit code 127 and `./firsthand` never runs.

Then say what's bothering you, the way you'd say it to a friend:

> On our shared phone line, two short rings and a long one meant one particular house. My sister swears there was also a ring that meant everyone should pick up because there was a fire. Did other districts do that, or has she remembered one bad afternoon as a rule?

It works for hours if you let it. Leave it overnight and talk to it in the morning:

- "What's the best message you found?"
- "What don't you understand yet?"
- "Is that really true, or do you just want it to be?"
- "Forget the fires. Tell me more about the medicine shows."

To wander through what it has collected, now or while it's still working, run `./firsthand open`. Type a word and see when people said it, then open the conversation.

To run it with nobody watching:

```sh
claude -p --allowedTools "Bash,WebSearch,WebFetch,Edit,Write" -- "your question"
codex exec -s workspace-write -c sandbox_workspace_write.network_access=true "your question"
```

## What it's for, and what it costs

**Use it when the answer is in what people said to each other, in passing, before anyone knew it mattered,** and you want to read those people yourself. Who noticed first. Where a belief came from. Whether everyone remembers it, or only your family. What a trade knew that its customers didn't. When something quietly stopped.

**If a web search could answer it, ask your agent to dig hard and don't bother with this.** It's no better than any other research agent on this week's news, and it can't see Facebook, Reddit, Discord or anywhere you have to sign in.

**A story took from 46 minutes to a little over three hours and used $17 to $49 of Claude Opus 5.6 at list prices,** in the five we measured. On a subscription that's a large bite of your allowance.

We gave four of those questions to the same model without this folder, offered it as much money and time, and had AI judges compare the answers blind: Opus 5.6, the model that wrote them, on all four, and Fable 5.2 as well on two. It came out even: they preferred firsthand's on two (nights in Lagos cybercafes, pressure cookers in Mexico City; two judges each) and the plain agent's on two (typing Russian in Latin letters, starting an aquarium without fish; one judge each). The plain agent spent less, 40 to 88 per cent of what firsthand did. Four questions can't settle much, and `AGENTS.md` and the tools have changed a little since. What decided three of them was who found evidence from the asker's own town or country, so say where you are and when you were there.

## See one

```sh
./firsthand show example
```

People in Lagos say they learned a trade in the cybercafes, when one small price bought the whole night. Is that true, or something we like to say now? This is one of our own test questions, asked as a nurse who grew up near one. The answer came out of a 2004 survey of 61 overnight customers, the comments under a 2006 blog post about the ban, and 19 developers telling a magazine how they started. We've shortened it since, and kept only the passages it rests on.

The timeline shows how many messages survive each month in the story’s archives. Red marks show the ones it cites. The messages each paragraph rests on sit beside it, as they were written. `./firsthand show` does the same for any story you make.

## Where things are

| | |
| --- | --- |
| `stories/` | One folder for each story: the story, the reporter's notes, and the programs it wrote |
| `library/` | Everything collected, in one SQLite file, shared by all your stories |
| `AGENTS.md` | What the agent is told. Most of firsthand is this page |
| `PLACES.md` | Where people talked, how to get at it, and what's wrong with it |
| `newsgroups.txt` | 34,000 newsgroups you can collect, with roughly how many messages each has |

`stories/` and `library/` stay out of Git. A big story can collect several gigabytes. To clear the library, delete the `library` folder.

**What leaves your computer:** what the agent reads goes to its maker, Anthropic or OpenAI, as with anything else you do there. The sites `./firsthand` reads see a visitor that says it's firsthand; the agent's own web search and page reader say who they are.

**The people in it.** It's told never to sign in, post or contact anyone. `./firsthand` never collects from a site that asks programs to stay out, though it reads the Internet Archive's copies more than a year old, and the agent may open one page there with its own web reader. As messages are saved, their writers' names become labels, and email addresses and phone numbers written the American or international way are taken out; other phone numbers can stay. A name someone put inside a message stays, and the links open originals that show who wrote them. What someone wrote in public in 1997 is still theirs, so think before you publish.

## Change it

Read [PRODUCT.md](PRODUCT.md) first. The most useful changes are a clearer sentence in `AGENTS.md`, or a place we don't know about in `PLACES.md`.

## Licence

[MIT](LICENSE). That covers the tool. The messages and passages it collects, and those quoted in the example, belong to the people who wrote them.
