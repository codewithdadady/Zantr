# Step 5: twenty-four cases

Choose 24 episodes that teach the most: at least 8 winners, at least 8 losers, at least 4 times he stayed out or went into cash, and at least 4 mistakes he admits.
`worksheets/cases.txt` lists your trades, the mistakes and the times in cash. Spread the cases over the years where the letters allow it, and prefer those he wrote much about.
**Open the letters again** for each case: those before the decision, those during it and those after it.

Write `answers/cases/01.json` to `answers/cases/24.json` (an invented example):

```json
{"title": "Brightwater Fiber: a breakout without volume", "kind": "loser", "trade": "BWFX-1", "decision": "1998-12-31",
 "before": [{"kind": "finding", "text": "He names $43.25 as the buy point of a flat base.", "cites": ["1998-12-28:9"]}],
 "then": [{"kind": "finding", "text": "The model buys at $43 1/2.", "cites": ["1999-01-05:4"]}],
 "after": [{"kind": "finding", "text": "It is stopped out at $41. He calls the missing volume the first warning.", "cites": ["1999-01-05:4", "1999-01-05:5"]}],
 "lesson": [{"kind": "inference", "text": "He gave the trade only a few days to prove itself.", "cites": ["1999-01-05:5"]}]}
```

- `kind`: winner, loser, cash or mistake. `trade`: the id from your step 2, or empty.
- `decision`: the day on which he decided. **`before` may only use letters up to that day**, so that a reader can think it through without knowing the end. `after` may only use
  letters from that day on.
- `lesson`: one or two blocks. If he draws the lesson himself it is a `finding`, if you draw it, an `inference`.
