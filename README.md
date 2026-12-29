# deep-research

**A research skill for AI agents that reopens every source and checks that the quote is really there.**

AI research reports look convincing even when a quote was never in the source or a number came from memory. This skill makes the agent keep a notes file, one claim per line with its exact quote, and then runs two plain Python scripts over it. If a quote is missing or the research is too thin, the script fails and the agent has to go back.

## What the check looks like

Five claims about who is on a list, modelled on mistakes an agent made in a real run (the names are invented). Only two hold up, `found` and `absent`:

```
$ python -I scripts/verify_quotes.py tests/fixtures/lists/wrong.md

## Quote check 2026-12-28

| Line | Result | Source | Quote |
|---|---|---|---|
| 2 | found | eligible.pdf | Centro de Investigación en Geografía del Norte, A.C. GeoNorte |
| 3 | MISMATCH | eligible.pdf | Centro de Investigación en Geografía del Norte, A.C. GeoNorte |
| 4 | NOT FOUND | eligible.pdf | Universidad de Arenales |
| 5 | absent | eligible.pdf | not:Universidad de Arenales |
| 6 | PRESENT | eligible.pdf | not:Universidad Autónoma de Colinas |

Summary: 1 MISMATCH, 1 NOT FOUND, 1 PRESENT, 1 absent, 1 found
```

- `MISMATCH`: the quote is real, but it is about someone else.
- `NOT FOUND`: the source doesn't say it.
- `PRESENT`: the agent said a name was not on the list, and it is.

You can run this yourself without a network connection.

## Install

You need Python 3.10 or newer and an agent that reads `SKILL.md` files.

```bash
git clone https://github.com/Davidtar12/deep-research-skill ~/.claude/skills/deep-research
pip install -r ~/.claude/skills/deep-research/requirements.txt
```

That path is for Claude Code. For another agent, clone into the folder where it looks for skills. If your system has no `python` command, use `python3`.

The agent runs the scripts with `python -I`, which ignores packages installed with `pip install --user`. If PDFs show up as `can't open`, install into a virtual environment and run the agent from there.

Then ask for research the way you normally would:

> Research whether we should move from Postgres to ClickHouse for event analytics.

## How it works

1. **Plan.** The agent shows its criteria, options and effort level, and waits for your OK.
2. **Notes.** Every finding is written as it is read: claim, source, exact quote, date and type of source. Another agent can resume from that file.
3. **Rounds.** Each round ends with the questions a skeptical expert would still ask. The last one stress-tests the top options with dates and money.
4. **Checks.** Both scripts must pass before the report is written.
5. **Report.** Markdown plus one HTML file that opens offline. Its figures must appear in the notes.

| Effort | Rounds | Sources | Primary | First-hand |
|---|---|---|---|---|
| Quick | 1 | 3 | 1 | 0 |
| Standard | 3 | 10 | 4 | 1 |
| Deep | 5 | 20 | 8 | 3 |

## Scripts

They also work without an agent.

| Script | What it does |
|---|---|
| `verify_quotes.py` | Reopens each source and looks for the quote |
| `check_notes.py` | Fails if the research is thinner than its effort level, or the report has a figure that is not in the notes |
| `fetch.py` | Opens a page, PDF or local file and searches inside it |
| `report_html.py` | Turns the Markdown report into one HTML file. HTML copied from a source is shown as text, never run |

## Limits

- A matching quote proves the source says it, not that the source is right or that the conclusion follows.
- It reopens web pages, PDFs, text, data and code files, and `owner/repo@<sha>:path` in public GitHub repos. Not Excel or Word files.
- Pages behind a login or a JavaScript check can't be reopened. They show as `can't open`, or as `NOT FOUND` when the site answers with a normal-looking page.
- The figure check looks at amounts of money, percentages, decimals and numbers of three or more digits. It skips other whole numbers under 100 and anything that looks like a year (1900 to 2099 with no currency). It only checks that the figure is somewhere in the notes, not that it is used for the right thing.
- The tests cover the scripts, not how well each model follows the instructions.

## Tests

```bash
python tests/run_tests.py
```

50 cases, no network needed. Many are bad notes or false quotes that must fail. The test files are in Spanish on purpose, to cover accents.

## Credits

Parts of `SKILL.md` are adapted from [agent-skills](https://github.com/arjunprabhulal/agent-skills) by Arjun Prabhulal and from [DeerFlow](https://github.com/bytedance/deer-flow), both MIT. This project is [MIT](LICENSE) too.
