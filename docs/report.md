# Handover report

16 December 2026

**The site is complete.** All 4,291 readable letters were read twice by different AIs, the two versions were compared and merged, and the study you asked for is written:
what he did, why, how, when, and what can be learned. One thing is still missing: price charts, which need price data.

## What is new since the last report

- **The study.** About 3,000 words in six parts. Each claim has a small number that opens his own sentence. The short version stands on the first page.
- **26 portraits, one for each year,** and a picture of all years: how he saw the market and when he stood aside.
- **24 cases to think through:** 8 that worked, 8 that failed, 4 waits in cash, 4 mistakes he admits. You see what he knew, decide, and then read what he did.
- **Read twice.** The page Coverage and quality shows how the two readings compared, and all 114 places in which the letter itself had to decide.
- The eight open questions are answered. Nothing waits for you.

## Your files

| | |
| --- | --- |
| Files in the folder | 4,121, all unchanged (compared with their checksums on 16 December) |
| Letters supplied | 4,307, from 2 January 2000 to 7 May 2025 |
| Letters that can be read | **4,291**, all read for meaning |
| Empty pages, so the letter is lost | 11 |
| Set aside, not his letters | 3: two study websites somebody made from the letters, and their data file |

## How the two versions were merged

ChatGPT's agent was stopped after 296 of 685 letter files. It had finished 2000 to 2006, the years with the model portfolio.

| Years | First reading | Second reading |
| --- | --- | --- |
| 2000 to 2006 | Claude | ChatGPT, from scratch |
| 2007 to 2025 | Haiku | Sonnet, Opus and, for 210 letters, ChatGPT |

| What was compared | Result |
| --- | --- |
| Trades of the model portfolio | 188 in mine, 190 in the other, 179 in both. None was a win in one and a loss in the other |
| Stated cash levels | 196 of 196 the same |
| His view of the market, in 3,058 letters | 80 % the same, 19 % one reading saw both sides, 1 % opposite |

Every difference between the trades was looked up in the letter. About 30 trades were added, about 25 turned out to be mere picks, and some 20 of his own positions could be closed
because he writes elsewhere that he sold everything.

## What is in it

| | |
| --- | --- |
| Trades | 342 |
| Market notes | 9,532 |
| Remarks on single stocks | 6,907 |
| Notes on method, decisions, psychology, cash, lessons and sectors | 5,101 |
| Charts he printed, by stock and day | 64,648 |
| Practice | 3,683 cards, 2,929 quiz questions, 111 decisions, 24 cases |

**His results, as far as the letters document them**

| | Trades | Won | Lost | Even | Result unknown |
| --- | --- | --- | --- | --- | --- |
| Model portfolio, 2000 to July 2003 | 119 | 13 | 62 | 1 | 43 |
| His own and his chat room's trades | 223 | 45 | 3 | 0 | 175 |

The model portfolio lost about 3 % on average in the 48 trades that can be measured. It ran through a crash, and it is not his own account. Outside it he tells of trades mostly
when they had worked, so that share of wins says little.

## How right it is

- **Trades.** In two fresh random samples, 52 of 55 trades were right in every detail. The other three had a gap: a missing result, a position booked twice, a sale not applied. These
  are corrected, and I looked for more of the same kind in all trades.
- **The study.** Code checks that each cited sentence exists, that each figure is printed there and that quotations are word for word. It cannot check whether a sentence was understood.
  So I read about 200 statements beside their sentences, first those that looked least alike. Eight needed a correction, and all eight are done. A random sample of 26 others was right.
- Expect a few mistakes among thousands of entries. Every entry leads to its sentence.

## The 12 acceptance criteria

| | Criterion | State |
| --- | --- | --- |
| 1 | Every file accounted for | Verified |
| 2 | Every fact leads to its sentence | Verified |
| 3 | Trades put together correctly | Checked as described above |
| 4 | Numbers are right | Tested against results worked out by hand |
| 5 | All themes of the brief | Built and filled |
| 6 | Charts | His own charts are named and linked. Charts rebuilt from prices need price files |
| 7 | Links between everything | 1,661 links, none dead |
| 8 | Ask | Works; tested on invented letters |
| 9 | Practice without hindsight | Tested |
| 10 | The site works | 54 pages in light, dark and on the phone without a fault, 19 of 19 walks |
| 11 | Repeating, stopping, correcting | Tested |
| 12 | An honest report | This page |

560 automatic tests pass.

## Still open

- **Price history.** Nothing was downloaded. Without it there are no rebuilt charts and no best or worst point of a trade.
- **His ten golden rules** are printed in the letters only in parts; mostly he points to them.

## What you should know

- **What he earned is not in the letters.** After July 2003 there is no balance, no yearly return and hardly any position size.
- Whether he was mostly in cash in a stretch of a year is a judgement from reading. "Almost half of the time" is an estimate.
- AI reading sends letters to Anthropic, and the two kits sent letters to OpenAI. `ZANTR_AI_PROVIDER=off` in `.env` stops the first.
- Copies of the database from before this day's work are in `data/backup` (about 450 MB). You can delete them.
