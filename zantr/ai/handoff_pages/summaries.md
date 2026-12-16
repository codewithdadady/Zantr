# How to summarise a topic

Each file `work/topics/NAME.summary.txt` holds passages from the letters, numbered E1, E2 and so on, with their dates. Write `answers/topics/NAME.summary.json`:

```json
{"blocks": [{"kind": "finding", "text": "In 2003 he put the stop no more than 2 points below the purchase price.", "cites": ["E7"]},
            {"kind": "quote", "text": "Believing in my stops is heavenly.", "cites": ["E2"]}], "follow_ups": []}
```

Use exactly these fields, and leave `follow_ups` empty. Four to six blocks are right; say when he said it. The full instruction:

---

{{summary_rules}}

---
