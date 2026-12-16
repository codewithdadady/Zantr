# How to group the notes

Each file `work/topics/NAME.groups.txt` holds the notes on one topic, numbered N1, N2 and so on. Write `answers/topics/NAME.groups.json`:

```json
{"groups": [{"statement": "Cut a loss at once.", "members": [{"note": "N3", "relation": "supports"}, {"note": "N17", "relation": "variation"}]}]}
```

Use exactly these fields. A file usually gives between two and twelve groups. Notes that stand alone are left out. The full instruction:

---

{{groups_rules}}

---
