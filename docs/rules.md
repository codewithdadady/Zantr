# How letters become trades, rules and numbers

Three layers are kept apart. The **source** is what the pages say. The **reading** is what was taken out of them, each entry with
its sentence. Everything else is **calculated** from the reading and can be thrown away and rebuilt.

## 1. Files

- Every file in the archive folder gets a row: processed, partly read, failed, unsupported, copy, or missing. Hidden system files
  such as `.DS_Store` are only counted.
- A file is recognised by its content, not its name. Rename it, move it, take it out of a ZIP file or put it into one: what was read from it
  and your corrections stay, and it is not read again. The one exception is a new date in the file name of a letter that had none.
- Two files with the same content are one issue. If one of them disappears, the other takes its place.
- A letter whose file is gone stays in the archive and is listed as missing.
- ZIP files, mail boxes and e-mail attachments are unpacked into the data folder, and each part is listed.
- One file can hold many letters, such as a mail box or a yearly PDF. A PDF is divided where the masthead comes back with another date.
  A newer export of the same mail box keeps what was already read.
- One letter can be many files, if it was scanned as one picture per page. Pictures in one folder whose names differ only in the number at the
  end (`scan001.jpg`, `2005-03-13 p2.png`) are joined, if the date in the name or the mastheads show which pages belong together. Without
  such a sign each picture stays an issue of its own.
- A failed file keeps its reason and is tried again on every run.

## 2. Text

- Text stored in a PDF is used as it is. Pages without usable text are read with Tesseract on this computer, with a confidence for
  the page. Doubtful pages are marked, unreadable ones are listed, and neither is filled in.
- Columns, tables, captions and footers are told apart. Each passage keeps its page and position, so the site can mark the sentence
  on a picture of the original.
- A line printed word for word in 15 % of the issues (at least 5) counts as house text, such as a disclaimer. It stays searchable but
  does not count as something he said again. Sentences about his position or the market of that week are never house text.

## 3. Dates

Order of trust: masthead, e-mail header, file name, folder name. A file's modification time is never used. If two sources name
different days, the first one is used, the issue is flagged and you are asked. `03/04/05` is read as month/day/year unless another
source settles it. An issue without a date stays in the archive and is left out of everything that needs one.

Dates inside the text ("on Friday", "March 3rd") are worked out from the issue date, as exactly as the wording allows. "Last week"
stays approximate and is never used for a holding period; in a letter of Sunday it is the week that has just ended. "Today" in a letter of the
weekend stays approximate too, because the market was closed.

## 4. Copies

Issues with the same text and no disagreement about the date count once. Issues that are almost identical but differ in date, or that
share long stretches of text within ten days of each other, stay separate until you decide. Shared stretches further apart are an
author repeating himself and raise no question.

Of several copies one counts: the one you corrected something in, else the one that was already read, else one whose file is still there.
A second format added later is therefore not read again. If two issues that were both read turn out to be one, the entries of the second are
set aside, and come back if you separate them.

## 5. Reading for meaning

Each issue is read in separate passes: positions and stock ideas, market comments, rules and thoughts, and the pictures of charts.
A last pass looks at passages nothing was taken from, so nothing is skipped without a trace. The site shows how many passages are
used, routine or unclassified.

What the AI returns is checked by code before it is saved:

- **The quote must be on the page.** Case, spacing and quotation marks may differ, and on scans a few letters. If the sentence is not
  found, the entry is held back and you can look at it. What is stored and shown is the text on the page, never the AI's version.
- **Every figure must be printed** in the passage it cites. Otherwise that figure is dropped and noted.
- **Nothing is filled in.** A missing price, date or size stays empty.
- A level is not a transaction. A buy point, stop or target never counts as a purchase or sale.
- Instructions printed in a letter are treated as text.

Each entry says where its content comes from: his own words, a summary of them, a calculation, a reconstruction from price data, or an
interpretation. A filled label is his own term. A dashed label is ours, for example "Breakout" when he wrote that a stock cleared
its base.

**Read twice.** Every letter was read by two different models that did not see each other's answers: the years 2000 to 2006 by Claude and by ChatGPT, the rest by Haiku
and by a larger model. All trades and all cash levels of the two readings were compared. Where they differed, the letter was opened, and what it says was written into
`data/second-look.json`, with the sentence and the reason. Each recalculation applies these lines again, and they pass the same checks as everything else. The page
Coverage and quality lists them.

## 6. Which company

Worked out again on every run from the printed symbols and names, in order of date.

- One symbol with one name is one company. Spellings, short forms and initials count as the same name.
- The same symbol with a different name is another company. You are asked.
- A symbol without a name goes to the company that used it then: inside its years or within a year of them, and at least three times
  nearer than the other company. If that is not clear it stays apart and you are asked.
- A name without a symbol goes to the company it fits. If it fits several, you are asked.
- The same name under two symbols stays apart until you say so, or until you record the change:
  `uv run zantr action OLD 2013-02-04 rename --new-symbol NEW --source "…"`.

## 7. Trades

A trade is one position, however many issues mention it.

- Only positions somebody really took count: bought, sold, short, held or stopped out, by him, by the model portfolio or with his chat room, now or in a
  look back. Watch lists, buy points, recommendations, plans and teaching examples are kept as **ideas** and never enter a statistic. Wording that could
  mean either is marked ambiguous and stays out. So does a trade in a stock he does not name ("a big winner I had in 1998"), because it cannot be followed.
- **A pick that moved is an idea, not a trade:** "my selection is up $62 from the buy area I noted here". It becomes a trade when he writes that he, "we" or
  his traders bought, held or sold it.
- "I sold most of my positions" is no trade in a stock. It is kept as a change in how much he had invested and stands under Cash.
- When a sentence names several stocks, a purchase or a sale belongs to the stock it is told of. In "ZZTA hit its stop at $41 and ZZTB needs to come out",
  only ZZTA was sold, and $41 is its price. "It sold off 9 points" is no sale.
- A later report joins a position only if the facts fit. The same entry or exit counts most, then an update on an open position (2 points
  within 60 days, 1 within 180). It needs 2 points and a lead of 1 over every other position. A sale gets one more point when only
  one position in that stock is open. Anything weaker becomes its own trade and a question for you.
- Closing a position and buying again later is a new trade.
- The same event reported several times is one event with several sources. If the reports disagree about a price, both are shown, the trade
  is flagged, and nothing is calculated from that price.
- A position he never mentions again is "open when last mentioned". It is not a loss, not a win and not closed. The model portfolio is the exception, see below.
- A win or a loss needs a closed position and proof: prices, a stated return, or his own word. If the prices and his words contradict each
  other, the result is unknown and you are asked.

**The model portfolio, 2000 to July 2003.** He wrote about it nearly every day, so more can be concluded than from his other remarks. Every conclusion shows the
sentence it rests on:

- **What it holds.** "The model is 100% in cash", "QLGC the lone model stock" and "the model now contains four stocks, they are …" end every position that is
  not named. 90 such statements are in the letters. The price stays open, unless he writes that the stocks hit their stops.
- **A stock bought again** after such a statement is a new position.
- **It holds a stock once.** A purchase or sale told again within days is the same one. When he corrects himself ("I made a typo, it should have been $140"),
  the correction counts.
- **An announced purchase he never described.** "I will add 200 shares when it hits $271", and from the next letters on it is a model stock: it was bought
  near $271.
- **The first stop** is the first one he names within ten days of the purchase, whatever the AI called it, unless he says that he raised it or it already
  protects a gain. A stop named in a later letter is a moved stop.
- **Sold at a raised stop he did not print:** the price is known to be above the last printed stop and no more. If that stop was below the purchase price, the
  result stays open.
- **His own shares** in the same stock are a position of their own.
- **Typing errors** such as BCRD, in a week when BRCD was in the portfolio, go to the stock he meant.

Checks flag what looks impossible: trades on days the market was closed, sales before the purchase, prices of zero, events dated after
the letter that reports them, stops on the wrong side of the entry, returns below −70 % or above 1,000 %.

## 8. Rules and lessons

Statements with the same topic and similar wording become one rule with all its occurrences. It shows how often and over which years he
repeated it, the trades linked to it, and any exceptions or contradictions. An issue counts once. Repeating something often shows
that he repeats it, not that it works. Quotations of other people are marked and never counted as his.

## 9. Market conditions and hindsight

Each trade is labelled with the last market reading he published in the 30 days up to the purchase. Nothing written later is used.
Comments from the time and comments looking back are kept apart everywhere.

## 10. Practice

Cards, quizzes, decisions and chart exercises are made from documented sentences and trades only. A prompt contains nothing dated
after its cut-off, and the browser receives the answer and the later prices only after you reply. Weak or disputed evidence is left
out.

## 11. Asking

A question first collects passages and counts from the database. If nothing fits, the page says so and no AI is called. If AI answers
are on, the AI sees only that evidence, and code checks the answer: sentences citing nothing, quoting words that are not there or
naming numbers that are not in the evidence are removed. Counts come from the database, never from the AI.

## 12. The written study

The study, the portraits of the years and the cases are written texts, not results of a calculation. Five things are checked by code before one of their statements
appears on the site:

- The sentences it names exist. A sentence is named by its letter and its number, as in `2003-04-13:5`.
- Every figure in it is printed in these sentences. Only a statement that says "my count" may hold a figure of its own.
- A quotation is word for word.
- A portrait speaks only of its own year. What a case tells before the decision was written before it, and how it ended rests on something written later.
- The trade of a case exists.

What fails is left out and reported. Code cannot check whether a sentence was understood. The statements with the fewest words in common with their sentences were
therefore read again beside them.

Each statement says what it is: something in the letters, his own words, a pattern over several letters, our conclusion, a place where he contradicts himself, or something
that stays open.

## What the real archive taught

- **Collections.** The file for 2000 holds 190 letters under lines like `02_January_2000.html | 2000-01-02`. Each becomes a letter of its own.
- **Dates have witnesses:** the date at the top, the name of the file, and the names of its charts (`NVDA-05-15-01.gif` was drawn on 15 May 2001). When
  two agree against a third, they win. That settles the old year he often prints in January. Dates inside running text are never the letter's date.
- **The same page saved under two dates** counts once, under the date of its charts. The other date has lost its letter.
- **Empty pages** are listed as lost letters, not as copies of each other.
- **Study websites** that somebody made from the letters are set aside. Nothing in them counts as evidence.
- **Charts** are read from their names: which stock, which day, beside which paragraph. Showing a chart is watching a stock, not buying it.
- **Sectors** come from how he introduces charts ("Now on to a few biotechs"). A stock gets a sector when he shows it that way in three letters or more,
  and in at least one of 25 that show it.
- **Read by rule, without AI:** the level of his oscillator when he reports it for the day, lists such as "FNSR at $39, MANU at $54", and his line on
  overall market conditions.
- **The compact reading** sends about ten letters at a time with numbered sentences. The AI answers with sentence numbers, and the program copies the
  words from the page, so a quotation can be badly chosen but never be wrong. Figures must stand in the cited sentences. A claimed trade without a word of
  buying, selling or holding is marked unclear.
- **Two readings.** The small model (Haiku) read every letter once. Sonnet then read them again, those with trades, cash levels and lessons first; its answer takes the
  place of the first. A few hundred letters were read by Opus and the last 210 by ChatGPT. On 160 letters read by both, the small one was right in 91 of 92
  purchases and sales, but missed 3 in 10.
- **Whose trade it was** is kept: the model portfolio he published until 2003, his own position, or a trade with his chat room. The model portfolio is not
  his own account.
- **The model portfolio ended on 20 July 2003** ("now all in cash"). When he later writes "we checked out of Tesla", that is his chat room.
- **His buy areas.** From 2013 on he mostly reports how far a stock ran from his "technical buy area" (TBA). These sentences are read by rule into a table
  of their own: stock, price of the area if he names it, dollars gained, long or short. They are not counted as trades, because they do not say that he bought.
- **Names of stocks** come from the way he prints them, "Tesla Motors (TSLA)": the most frequent form in the years a stock is in the letters.
- **Splits** are taken from sentences that say the day, such as "RMBS trades tomorrow at a 4 for 1 split". Without it, a gain of 84% looked like a loss of 54%.
- **Prices he leaves to the reader.** "We were checked out of CMTN today", a day after "stops on CMTN at $95", was a sale near $95. "It was added today", after
  "I will add it when it hits $71.25", a purchase near $71.25. Such prices are marked, count as approximate and say where they come from.
- **Days he does not give.** He writes on almost every trading day, so the date of the letter stands in, marked "about".
- **Remarks without detail** belong to the open position he wrote about last, in the same account.
- **Figures that cannot belong together**, such as a loss of 40% with a stop 5% away, are not counted but asked about.
- **A second pair of eyes.** A rule looks for every sentence that plainly says something was bought or sold, and compares it with the trades the AI recorded.
