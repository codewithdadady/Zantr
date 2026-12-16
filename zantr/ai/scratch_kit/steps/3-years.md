# Step 3: the portrait of a year

The worksheet `worksheets/years/YEAR.txt` holds everything you recorded about a year: one line for every letter, what he said about the market, results he
stated, his most important notes and your trades. Read it from beginning to end and write `answers/years/YEAR.json` (an invented example):

```json
{"year": "1999", "headline": "Fully invested until March, then half a year of waiting",
 "phases": [{"from": "1999-01-03", "to": "1999-03-21", "market": "bullish", "stand": "aggressive", "cash": "", "text": "He buys breakouts in fiber optics and stays fully invested.", "cites": ["1999-01-12:3", "1999-02-07:5"]}],
 "blocks": [{"kind": "finding", "text": "He raises his stops every week as long as a stock rides its 10-day average.", "cites": ["1999-02-07:8", "1999-03-01:2"]},
            {"kind": "gap", "text": "He does not say how large his own positions were.", "cites": ["1999-02-07:5"]}],
 "leaders": [{"name": "Fiber optics", "stocks": ["BWFX"], "text": "The group that leads until March.", "cites": ["1999-01-12:3"]}],
 "changed": []}
```

- `phases`: two to nine stretches that cover the whole year, without gaps or overlaps. `market` is how he saw it: bullish, bearish, sideways or mixed. `stand` is what he
  did: aggressive, normal, defensive, mostly_cash, all_cash or unknown. `cash` is his own wording when he gives a level, otherwise empty.
- `blocks`: six to sixteen findings about the year. What did he do, and why? What worked and what failed? Which mistakes does he admit? What did he teach again and again?
  What do the letters not say? `kind` is finding (he says it), quote (his exact words), pattern (you see it in several letters), inference (your conclusion),
  disagreement (he contradicts himself) or gap (the letters leave it open).
- `leaders`: the groups and stocks that led, as he describes them.
- `changed`: one to six findings on what is different from the years before. Read your earlier portraits for it. For the first year the list is empty.
- Figures only as printed in the cited sentences. If you counted something yourself, describe it in words ("in most letters").
