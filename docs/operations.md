# Running it

All commands start with `uv run zantr`. Add `--workspace fixture` right after `zantr` to use the test workspace instead of the
real archive, for example `uv run zantr --workspace fixture status`.

## Commands

| Command | What it does |
| --- | --- |
| `process` | Lists all files in the archive folder, reads what is new or changed, lets the AI read waiting issues if it is switched on, then recalculates everything. |
| `process --no-ai` | The same without the AI. |
| `process --sample N` | Lets the AI read only N waiting issues, spread over the whole period. Good for a first look at quality and cost. |
| `process --reread` | Reads every file again, for example after changing the scan language. |
| `process --reextract` | Sends every issue to the AI again. This costs as much as the first time. |
| `rebuild` | Recalculates trades, statistics, links, practice material and search from what is already stored. Seconds, no AI. |
| `status` | What is in the archive, what is missing, what is set up. |
| `estimate` | What AI reading of the waiting issues would cost with each model. |
| `batch submit`, `batch collect` | AI reading through the Claude batch service at half price. Submit, wait some hours, collect. Claude API only. |
| `serve` | Starts the website. `--host` and `--port` override the settings. |
| `prices PATH --source … --adjustment …` | Imports daily prices from one CSV file or a folder. `--symbol` names the stock when the file name does not, `--company` when a symbol stands for two companies. |
| `action SYMBOL DATE KIND --source …` | Records a split, reverse split, dividend, rename, merger or delisting, with `--ratio` or `--new-symbol`. |
| `process --patient --portion 240 --pause 60` | Reads until nothing waits, with a rest between portions. `read-archive.sh` starts it. |
| `process --from 2002-01-01 --to 2002-12-31` | Lets the AI read only these letters |
| `process --improve` | Reads again, with the model set now, the letters that only had a first reading by the small model |
| `handoff` | Packs what is left to read for another AI, with instructions and a checker |
| `take-back PATH --model NAME` | Takes in its answers, from the folder or from `zantr-answers.zip`, and recalculates everything |
| `from-scratch [FOLDER]` | Packs all letters, without any result, for an independent study by another AI |
| `second-version FOLDER --model NAME` | Builds a separate database (`data-gpt/`) from the answers of that study. The first version stays as it is |
| `summaries`, `summaries --list` | Writes the topic summaries again that are out of date (up to 40 passages go to the AI for each), or only names them |
| `rebuild --answers` | Makes all entries again from the saved answers, after a change in the rules. Nothing is sent |
| `study` | Checks the texts in `data/study` against the letters and puts them on the site |
| `corrections export FILE`, `corrections import FILE` | Saves or restores everything you decided: corrections, answers to open questions, practice progress, saved questions. |
| `fixture` | Writes the invented test letters. Refuses to touch the real archive. |

The site can start the first two for you (Coverage and quality, "Read new files" and "Recalculate").

## Stopping and continuing

Press Ctrl-C, close the window or lose the power: nothing is lost. Each file and each AI reading is saved when it is done, and
the next `process` continues from there. Running it twice changes nothing and creates no duplicates. Two runs cannot get in each
other's way; the second one tells you that the first is still working.

When your Claude plan reaches its limit or the network fails, the AI part pauses, everything already read is kept, and the site
says how many issues are still waiting.

## Adding new issues

Put them into the archive folder and run `process`. Only the new files are read. You can rename and sort files at any time: each letter is
recognised by its content, and nothing is read twice. If you remove a file, it is listed as missing and what was read from it stays.

If the folder is suddenly empty, for example because a disk is not connected, the run stops and changes nothing.

## Settings

Settings are environment variables, usually in a file named `.env` in the project folder ([.env.example](../.env.example)).
A variable given with a command wins over the file.

| Variable | Default | Meaning |
| --- | --- | --- |
| `ZANTR_AI_PROVIDER` | `off` | `off`, `claude-cli` or `anthropic` |
| `ZANTR_AI_MODEL` | `claude-opus-5-5` | Which Claude model reads and answers |
| `ZANTR_AI_EFFORT` | `medium` | How long it thinks: `low`, `medium`, `high`, `xhigh`, `max` |
| `ZANTR_AI_WORKERS` | 4 | How many issues are read at the same time |
| `ANTHROPIC_API_KEY` | none | Only for `anthropic`, and only if you do not sign in with `ant auth login` |
| `ZANTR_ARCHIVE_DIR` | `archive/` | Where the newsletters are |
| `ZANTR_DATA_DIR` | `data/` | Database, extracted pictures, search index |
| `ZANTR_OCR_LANGUAGE` | `eng` | Tesseract language |
| `ZANTR_OCR_WORKERS` | processors minus 2 | Files read at the same time |
| `ZANTR_HOST`, `ZANTR_PORT` | `127.0.0.1`, 8420 | Address of the site. The test workspace uses 8421. |
| `ZANTR_PASSWORD` | none | Asks for a password. Required for any address other than this computer. |
| `ZANTR_ALLOWED_HOSTS` | none | Extra host names the site answers to, separated by commas |
| `ZANTR_WORKSPACE` | `archive` | Workspace to use when none is named |

If you sign in to the API with `ant auth login` while using Claude Code: should Claude Code warn that its own `/login` is expiring,
run `/login` first. Otherwise it can switch to the API sign-in and bill that account.

On the API, a request that Claude's safety filter declines is automatically tried on the model Anthropic recommends for that
case. This is switched on because trading letters with dramatic language can trigger false alarms.

## Privacy

- The server listens on this computer only. To open it from another device, set `ZANTR_PASSWORD`, then `ZANTR_HOST=0.0.0.0` and
  put the name you use in `ZANTR_ALLOWED_HOSTS`. Without a password it refuses to start on such an address. Over an untrusted
  network, put it behind HTTPS.
- Newsletters, database, `.env` and test data are excluded from version control.
- Text leaves the computer in one case: AI reading or AI answers are switched on. Then newsletter text, pictures of charts and
  your questions go to Anthropic. The site states this wherever it matters.
- Nothing else goes online. This is tested by running the whole pipeline in a macOS sandbox that kills the program on any
  connection (`tests/test_privacy.py`). The test exists because the PDF library had started to load a Microsoft component that
  reports the computer it runs on; that component is no longer installed (see `[tool.uv]` in `pyproject.toml`).
- Instructions inside a newsletter are treated as text. The AI has no tools, no files and no internet when it reads.

## Backing up and moving

The originals plus your decisions are enough to rebuild everything:

```bash
uv run zantr corrections export decisions.json
```

Keep that file and the archive folder. To avoid paying for AI reading again, keep the `data/` folder too. It also holds the written study (`data/study`) and what was
decided after the readings were compared (`data/second-look.json`), and neither can be calculated again. On a new computer, copy both folders, set up the project as in the
README, and everything is there.

Without the `data/` folder, import your decisions first and then read the letters. They are found by content, so their names may have
changed:

```bash
uv run zantr corrections import decisions.json
```

```bash
uv run zantr process
```

## Tests and checks

```bash
uv run pytest
```

```bash
uv run ruff check zantr tests
```

```bash
npm --prefix web run check
```

Two more checks use the website like a reader. They need Google Chrome (or its path in `CHROME`), which they start with an empty
profile and without a window. The first opens every page of the running test site and looks for script errors, failed requests,
requests to other computers, overflow, unnamed buttons, tiny text and dead links. The second works on a throw-away copy of the test
workspace and walks through nineteen tasks, from filtering to correcting, joining two stocks, leaving out a document, practising, thinking through a case, asking,
adding a letter and signing in.

```bash
npm --prefix web run check:pages
```

```bash
npm --prefix web run check:flows
```

`check-pages` also takes `--dark`, `--width 390`, `--shots FOLDER` and `--only /trades,/cash`.

## When something is wrong

| What you see | What to do |
| --- | --- |
| A file is listed as failed | The reason stands next to it under Coverage and quality, Files. A damaged PDF often works after opening it and saving it again. |
| "The archive folder is empty or cannot be reached" | Connect the disk, or check `ZANTR_ARCHIVE_DIR`. To really start over, move the `data/` folder away. |
| "The archive is busy for a moment" | A run is writing. Try again after a few seconds. |
| "Another run is already working" | Wait, or stop it on Coverage and quality. |
| A scan reads badly | Install the language (`brew install tesseract-lang`), set `ZANTR_OCR_LANGUAGE`, run `process --reread`. |
| A price chart is missing | The trade page gives the reason: no price file for the period, his price does not fit that day's range, or a split is not recorded. |
| The site shows an old version after an update | `npm --prefix web run build`, then restart `serve`. |
