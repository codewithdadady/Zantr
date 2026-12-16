# Step 2: the trades of a year

In the letters a trade is scattered: bought in one, the stop raised in another, sold in a third. Here you put the pieces together. A worksheet
`worksheets/trades/YEAR-N.txt` shows, stock by stock, what you recorded in that year's letters, with his sentences. Write `answers/trades/YEAR-N.json`
(an invented example):

```json
{"trades": [{"id": "BWFX-1", "sym": "BWFX", "co": "Brightwater Fiber", "by": "model portfolio", "side": "long", "state": "closed", "result": "loss",
  "events": [{"t": "planned_entry", "ref": "1998-12-28:9", "price": "$43.25"},
             {"t": "entry", "ref": "1999-01-05:4", "price": "$43 1/2", "date": "last Thursday"},
             {"t": "stop_hit", "ref": "1999-01-05:4", "price": "$41"}],
  "gain": {"ref": "1999-01-05:4", "words": "a small loss"},
  "why_in": [{"ref": "1998-12-28:8", "text": "It broke out of a flat base on heavy volume."}],
  "why_out": [{"ref": "1999-01-05:5", "text": "Volume dried up the day after the breakout."}],
  "setups": ["Flat base"],
  "story": "The model bought the breakout at $43 1/2 and was stopped out at $41 within days. He saw the missing volume as the first sign that something was wrong.",
  "lesson": "A breakout without volume on the next day deserves a tight stop.", "sure": "high"}],
 "left_out": [{"ref": "1999-03-02:7", "why": "He speaks of a stock his brother owns."}]}
```

## What belongs together

- **One trade** runs from the first purchase until everything is sold. Adding, selling a part and moving the stop belong to it. A purchase after everything was sold
  is a new trade with the next number: `BWFX-2`.
- **Whose trade it is** matters. The same stock in the model portfolio and in his own account are two trades. He does not always say whose he means. Decide from the
  letters before and after, and lower `sure` when it stays unclear.
- **A plan is not a trade.** "I will buy it at $50" becomes the first event of a trade only if he later says that it was bought.
- **The end is often missing.** `state` is `open` when he still held it in the last letter that mentions it, and `unknown` when not even that is clear. The `result`
  is then `unknown`. Never conclude a result from what you know about the stock.
- **An old trade told again** is the same trade. When he adds something about a trade you wrote in an earlier year, write it again completely under its old number.
  The worksheet shows your earlier version after "so far".
- If the worksheet is not enough, open the letters of the days in question in `letters/`.

## The fields

- `by`, `side`, `events` and `setups` as in step 1. An event names its sentence with `ref`. Prices and quantities as printed.
- `state`: open, partial, closed or unknown. `result`: win, loss, breakeven or unknown. A result needs a purchase price and a sale price, or a `gain` he states.
- `gain`: a result he states himself, with his exact words.
- `why_in` and `why_out`: his reasons, in your words. Leave them out when he gives none.
- `story`: two to four sentences that tell the trade from beginning to end. What did he do, and why? Say what the letters leave open.
- `lesson`: what can be learned from this trade. Only when the letters really carry one.
- `sure`: high, medium or low. How sure are you that these pieces belong to one trade?
- `note`: anything that explains an oddity, such as a stock split between purchase and sale.
- `left_out`: entries of the worksheet that turn out to be no trade, with the reason. Every `executed` and `retrospective` entry must be in a trade or here.
