# Step 1: the letters

Each file `letters/YEAR/YEAR-pack-NN.txt` holds up to eight letters in order of date. Every letter starts with its day, and its sentences are numbered.
Write one file `answers/letters/YEAR-pack-NN.json` with one entry for **every** letter of that file:

```json
{"letters": [{"id": "1999-01-05", "gist": "...", "market": [], "trades": [], "stocks": [], "groups": [], "notes": [], "claims": []}]}
```

`id` is the day in the headline, exactly as printed there. Look at `example/letters.txt` beside `example/letters.answer.json` first. The example is invented
and only shows the form.

Things to know:

- If a letter really has nothing to record, write `{"id": "...", "gist": "...", "empty": true}`. If a long letter really says very little, add `"short": true`.
- **A list of charts is no entry.** "Now let's look at some stocks {charts: AAPL BIDU NVDA}" only says which charts follow, and that is known already. Write a stock
  down when he says something about it: a pattern, a buy point, a move, a reason. Then it gets an entry of its own.
- A stock he trades but does not name gets `"sym": "?"`.
- `check.py` points to sentences that sound like a purchase or a sale and are in none of your trades. Look at them again. If it is no trade of his, of the model
  portfolio or of his chat room, write the sentence number under `"seen"`, for example `"seen": [14]`.
- Letters of 2000 to 2003 are long and full of trades: ten to twenty-five entries are usual. Later ones are short: two to eight entries. "Up $25 from my TBA" (his
  technical buy area) is a remark about a stock, of the kind `performance`. It is a trade only when he says that somebody bought or sold.
- Keep the order of the files. Reading the letters one after the other helps you to understand what he refers to.

---

RULES FOR EVERY ENTRY{{letter_rules}}
