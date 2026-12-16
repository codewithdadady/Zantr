# How to read the letters

Each file `work/letters/pack-NN.txt` holds up to eight letters, labelled L1, L2 and so on. Write one file `answers/letters/pack-NN.json` with one entry for
every letter of that pack. The text between the two lines below is the full instruction. "Return" means: write it into the answer file. Line breaks in
the JSON are fine.

Two additions:
- If a letter really has nothing to record, write `{"id": "L3", "gist": "...", "empty": true}`.
- Most letters in this job are short ones from 2022 to 2025. Two to five entries a letter are usual, more in a long one: what he says about the
  market, what he says about single stocks, and any advice or rule. "Up $25 from my TBA" (his technical buy area) is a stock remark of the kind `performance`. It is a trade only when he says
  that he, or his chat room, bought or sold.

---

{{letters_rules}}

---
