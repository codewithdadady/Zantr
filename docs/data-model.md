# The database

One SQLite file per workspace: `data/zantr.db` for the real archive, `data-fixture/zantr.db` for the invented test letters. The tables
with a comment on every unusual column are in [zantr/schema.sql](../zantr/schema.sql). Ids are worked out, never
random, so the same letters give the same ids when everything is built again.

```
source_file ─ issue ─ page ─ passage ─ chart_asset           what the letters say
                        │
                     citation                                 exact place of every quoted sentence
                        │
record ─┬ trade_report ─ trade_event, trade_reason            what was read out of them
        ├ mention          one remark about a stock
        ├ market_note      one reading of the market
        └ note             rules, psychology, cash, lessons, claims
                        │
episode ─ episode_event ─ episode_metric                      calculated: one row per real trade
principle ─ principle_member                                  calculated: one rule with all its occurrences
edge · learning_item · search index                           calculated
```

| Group | Tables | Notes |
| --- | --- | --- |
| Source | `source_file`, `issue`, `issue_overlap`, `page`, `section`, `passage`, `chart_asset` | A passage is an exact slice of its page's text, with its position on the page. `issue.edition_group` joins copies and names the one that counts. |
| Reading | `record`, `citation`, `trade_report`, `trade_event`, `trade_reason`, `mention`, `market_note`, `note`, `record_term`, `record_company`, `extraction` | `record.raw` keeps what the AI returned, untouched. `verification` says whether the quote was matched by code or checked by you. `status`: active, held (kept back, no proof), rejected (by you), superseded (a newer reading replaced it) or copy (read from a second copy of the issue, does not count). Wording and parsed value are separate columns (`price_text`, `price_low`, `price_high`). |
| Names | `company`, `company_alias`, `term` | One list of topics for setups, sectors, psychology, cash, lessons and so on. `term.origin` tells whether a topic was searched for or came from the letters. A topic without evidence is never shown as his practice. |
| Trades | `episode`, `episode_report`, `episode_event`, `episode_event_source`, `episode_metric`, `episode_term`, `link_candidate` | `episode_metric.value` is empty when unknown, and `reason` says why. `inputs` says where it comes from. |
| Knowledge | `principle`, `principle_member`, `edge`, `synthesis`, `passage_tag`, `passage_symbol` | `edge.basis`: documented, derived or inferred. |
| Prices | `price_series`, `price_bar`, `corporate_action` | Each series names its source and how it is adjusted. |
| Practice and asking | `learning_item`, `learning_state`, `learning_attempt`, `ask_thread`, `ask_message` | Questions and answers are stored in separate columns. |
| Your decisions | `correction`, `link_decision`, `company_decision`, `copy_decision`, `left_out`, and the settled rows of `review_item` | Applied again after every run. Exported with `zantr corrections export`. |
| Runs | `run`, `run_log`, `checkpoint`, `pending_batch`, `review_item`, `meta` | `checkpoint` is what makes a run continue where it stopped. |

Useful questions, for example with `sqlite3 data/zantr.db`:

```sql
-- every documented trade with its result
SELECT e.symbol, e.entry_date, e.exit_date, e.outcome, m.value AS return_pct
FROM episode e LEFT JOIN episode_metric m ON m.episode_id = e.id AND m.metric = 'return_pct'
ORDER BY e.entry_date;

-- the sentences behind one trade
SELECT i.publication_date, g.number AS page, c.quote
FROM episode_report r JOIN citation c ON c.record_id = r.report_id
JOIN passage p ON p.id = c.passage_id JOIN page g ON g.id = p.page_id JOIN issue i ON i.id = p.issue_id
WHERE r.episode_id = '…' ORDER BY i.publication_date;
```

When the reading rules change, `VERSIONS` in [zantr/__init__.py](../zantr/__init__.py) is raised, and the next run repeats only the
steps that changed.

**Added for the real archive**

| Table | What it holds |
| --- | --- |
| `shown_chart` | Every chart a letter links to: stock, day drawn, paragraph before it, address on his website |
| `buy_area` | His technical buy areas, and how far a stock had run from them, as he says |
| `episode_event.implied` | Set when a price is not in the report itself but follows from his stop or his plan |
| `episode_event.proof_passage`, `proof_quote` | Set when no report tells of the event: the sentence it follows from, such as "The model is now 100% in cash" |
| `synthesis` with `subject_type` year, case or study | The written study, filled from the files in `data/study`. `body` holds the text and, for each statement, the place of its sentences |
| `trade_report.classification='unnamed'` | He made the trade but does not say in which stock. It is kept and never counted |
| `synthesis.stale` | 1 when a fifth of the passages a summary was written from left its topic, or the topic grew or shrank by a fifth |
| `corporate_action` | Splits: from price files, from you, or from a letter that names the day |
| `reading` | Numbers he reports again and again. So far the level of his oscillator |
| `trade_report.account`, `episode.account` | Whose position it was: model portfolio, himself, chat room |
| `issue.gist` | One line by the AI on what the letter is about |

**Files beside the database**

| File | What it holds |
| --- | --- |
| `data/second-look.json` | What was decided in the letters after two readings were compared. Applied again at every recalculation |
| `data/study/study.md`, `years/*.json`, `cases/*.json` | The written study. Checked and loaded at every recalculation |
| `data/second/` | The second version of 2000 to 2006 by ChatGPT, kept for reference. The site does not use it |
