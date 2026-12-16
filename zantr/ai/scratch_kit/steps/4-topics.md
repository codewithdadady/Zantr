# Step 4: the topics

Each worksheet `worksheets/topics/NAME.txt` holds your notes on one topic from all years, in order of date, with his sentences. Write `answers/topics/NAME.json`
(an invented example):

```json
{"topic": "Stop losses",
 "groups": [{"statement": "Sell as soon as a stock falls back below the buy point.", "members": [{"ref": "1999-01-05:11", "relation": "supports"}, {"ref": "1999-06-20:4", "relation": "exception"}]}],
 "blocks": [{"kind": "finding", "text": "In his first year he puts the stop right below the base.", "cites": ["1999-01-05:11"]}]}
```

**Groups.** Put notes together when they express the same rule or principle, even in different words or years. The `statement` says exactly what the notes share, and no
more. Every member gets its relation: `supports` (says the same), `variation` (the same idea with another number or condition), `exception` (names a case in which it does not
hold) or `contradicts`. A group needs notes from at least two letters. Notes that stand alone are left out. Two to twelve groups are usual. Remarks about one single stock or day
are no rule.

**Blocks.** Summarise the topic in three to eight blocks, for somebody who wants to learn from him. What does he do, and why? Under which conditions? What changed over the
years, and when? Where does he contradict himself? What does he never say? The kinds are the same as in step 3. Give dates. Include one or two of his best sentences as
`quote`, word for word.
