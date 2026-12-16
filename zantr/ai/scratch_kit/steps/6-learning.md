# Step 6: learning material

Write ten files, one for each field:

{{learning}}

Each file `answers/learning/NN.json` has at least 8 cards, 6 questions and 3 scenarios (an invented example):

```json
{"field": "Stops and losses",
 "cards": [{"front": "Where did he put the first stop in 1999?", "back": "Right below the base.", "topic": "Stop losses", "cites": ["1999-01-05:11"]}],
 "questions": [{"question": "A stock he bought falls back below the buy point on the next day. What does he do?", "options": ["He sells at once", "He adds to it", "He waits for the earnings", "He moves the stop down"], "right": 0, "why": "He sells as soon as it is back below the buy point.", "topic": "Stop losses", "cites": ["1999-01-05:11"]}],
 "scenarios": [{"day": "1999-01-04", "situation": "The breakout is two days old and volume has dried up.", "cites": ["1999-01-03:5"], "question": "Hold, add or sell?", "he_did": "He let the stop decide and was sold out at $41.", "he_did_cites": ["1999-01-05:4"], "lesson": "A breakout needs volume on the days after it."}]}
```

- Ask about things worth knowing, not about small print. A question should be answerable by somebody who has understood his method.
- The three wrong options must be plausible, and clearly wrong according to the letters. Change the position of the right one; `right` counts from 0.
- In a scenario, `situation` may only use letters up to `day`, and must not give away what follows.
- Together the files should cover all years, not only the first ones.
