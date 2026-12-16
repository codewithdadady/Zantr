# Dan Zanger Archive

A private website for studying Dan Zanger's newsletters. It reads the letters, finds every trade, rule and market comment in
them, and links each one to the sentence it came from. Everything runs on your own computer.

It is a study tool. It gives no trading signals, places no orders, and its statistics describe the trades the letters
document. They are not his verified track record.

## Start

You need [uv](https://docs.astral.sh/uv/), Node 20 or newer, and Tesseract for scanned pages:

```bash
brew install uv node tesseract
```

Then, once, in this folder:

```bash
uv sync
```

```bash
npm --prefix web install
```

```bash
npm --prefix web run build
```

Start the site and open http://localhost:8420:

```bash
uv run zantr serve
```

## Add the newsletters

Put the files into the `archive/` folder, in any folder structure, or drop them on the site's first page. PDF, scans and
pictures, Word, RTF, web pages, e-mail (`.eml`, `.mbox`), text and ZIP files work. If they already live somewhere else, set
`ZANTR_ARCHIVE_DIR` to that folder in `.env`. Originals are only read, never changed, moved or renamed.

Set `ZANTR_ARCHIVE_DIR` in `.env` to read newsletters from another folder.

```bash
uv run zantr process
```

That lists every file, takes out the text, reads scans, and finds dates and duplicates. Run it again whenever you add files:
it picks up what is new and continues where it stopped. After this step you can already open and search every letter.

## Let the AI read them for meaning

Finding trades, reasons and rules needs an AI. **This sends the newsletter text to Anthropic.** It is off in a fresh copy; on this computer
`.env` uses your Claude login. The line in `.env` decides:

| Line in `.env` | What it uses |
| --- | --- |
| `ZANTR_AI_PROVIDER=claude-cli` | Your Claude login, through the `claude` program. No key needed. It counts against your plan's usage limits. |
| `ZANTR_AI_PROVIDER=anthropic` | The Claude API, billed per use. Sign in with `ant auth login`, or set `ANTHROPIC_API_KEY`. |
| `ZANTR_AI_PROVIDER=off` | Nothing is sent. Reading files, searching, charts and statistics still work. |

**In this archive every letter has been read.** You only need this step when you add letters. It reads everything that is still waiting: first Haiku, the small
model, so that the whole site fills up soon, then Sonnet, whose answers take the place of the first ones. Letters with trades, cash levels and lessons come
first. At the end Opus writes the topic summaries, or renews those whose topic has clearly changed. At a usage limit it sleeps and goes on by itself. Stop it
with Ctrl+C whenever you like. Every letter that was read is saved, and the next start goes on from there. To leave room in your plan for other work, put
`PAUSE=60` in front, and it rests an hour after every 500 letters of the second step:

```bash
./read-archive.sh
```

To see what is left and what it would cost, or to read only some letters:

```bash
uv run zantr estimate
```

```bash
uv run zantr process --sample 20
```

**What it costs.** With your Claude login there is no bill, it counts against your plan. All 4,291 letters filled several 5-hour limits on Pro; a few new letters
hardly count. With an API key, `uv run zantr estimate` names the price before anything is sent.

After a change in the rules, all entries can be made again from the saved answers. Nothing is sent, and it takes about 20 seconds:

```bash
uv run zantr rebuild --answers
```

Topic summaries are renewed only when their topic has clearly changed. This names those that are out of date, and without `--list` it has them written again:

```bash
uv run zantr summaries --list
```

## Let another AI do the reading

What is still to be read can be packed for another assistant, such as ChatGPT. **The kit holds text of the newsletters**, so whoever gets it can read it:

```bash
uv run zantr handoff
```

This writes the folder `handoff` and `zantr-handoff.zip`. Give one of them to the assistant and tell it to follow `START-HERE.md`. It checks its own work
with `check.py`. Take its answers in from the folder, or from the zip file it gives you. They pass the same checks as those of Claude:

```bash
uv run zantr take-back handoff --model "ChatGPT"
```

Do not run `./read-archive.sh` in between, or Claude reads the same letters. In this archive ChatGPT read the last 210 letters and wrote 47 summaries this way.

### A second version, from scratch

`uv run zantr from-scratch` packs **all** letters for an independent study by another AI: the letters, the rules and a checker, and nothing that was found in them so far.
The assistant works through seven steps (letters, trades, years, topics, cases, learning material, a study) in the folder `gpt-from-scratch` and never sees the first version.
Its answers get a database of their own. It is built from the original files and can be looked at with the same website:

```bash
uv run zantr second-version gpt-from-scratch --model "ChatGPT"
```

```bash
ZANTR_DATA_DIR=data-gpt uv run zantr serve --port 8422
```

**What became of it here.** ChatGPT's agent was stopped on 16 December 2026, after 296 of 685 letter files (2000 to 2006 complete). Its version was compared with the
first one, letter by letter. Where they differed, the letter decided. The years 2007 to 2025 were compared the same way, with two readings by different models.
What was decided is in `data/second-look.json` and on the page Coverage and quality, under "Read twice". The folder `gpt-from-scratch` is no longer needed.

## The written study

The pages **The study**, the 26 portraits of the years and the 24 cases are texts in `data/study`: `study.md`, one file per year and one per case. Every statement names
the sentences it rests on, such as `2003-04-13:5` for sentence 5 of that letter. This checks all of them and puts them on the site. A statement whose sentence does not
exist, whose figure is not printed there or whose quotation is not word for word is left out and named:

```bash
uv run zantr study
```

The texts were written by Claude; the portraits of 2000 to 2006 rest on the findings of ChatGPT. You can change them in any editor. Nothing is sent anywhere.

## His original charts

The letters only link to their charts; the pictures are on chartpattern.com. Open any letter and press **See his charts**. The site then opens
each chart there when you look at a letter, and keeps it on this computer. Until you press it, nothing is fetched.

## Price charts

Charts around his trades are rebuilt from daily price files you supply as CSV (date, open, high, low, close, volume; file
name = symbol). Only use data you are allowed to use.

```bash
uv run zantr prices path/to/folder --source "Where the prices come from" --adjustment split_adjusted
```

```bash
uv run zantr rebuild
```

## Try it without any newsletter

A separate test workspace holds invented letters by an invented author. Its pages carry a striped banner, and its data can
never reach the real archive.

```bash
uv run zantr fixture
```

```bash
uv run zantr --workspace fixture process
```

```bash
uv run zantr --workspace fixture prices data-fixture/prices --source "Invented test prices" --adjustment unadjusted
```

```bash
uv run zantr --workspace fixture rebuild
```

```bash
uv run zantr --workspace fixture serve
```

It opens on http://localhost:8421.

## More

| | |
| --- | --- |
| [docs/report.md](docs/report.md) | What was built, what was checked and how, and what is still open |
| [docs/operations.md](docs/operations.md) | Every command and setting, updating, backing up, privacy, tests, trouble |
| [docs/rules.md](docs/rules.md) | How letters are read, how trades are put together, how doubts are handled |
| [docs/metrics.md](docs/metrics.md) | Every number: definition, what counts, what is left out |
| [docs/data-model.md](docs/data-model.md) | The database |
| [docs/review.md](docs/review.md) | Answering open questions and correcting what was read |
| [docs/limitations.md](docs/limitations.md) | What it cannot do |
| [docs/design.md](docs/design.md) | Which parts of your Notion design library went where |
