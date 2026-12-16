-- Zantr archive database.
--
-- Three layers are kept apart on purpose:
--   1. Source      source_file, issue, page, section, passage, chart_asset   (what the newsletters say)
--   2. Extracted   record + its subtype tables, citation                     (what was read out of them, with evidence)
--   3. Derived     episode, episode_metric, principle, edge, learning_item   (recomputed by code from layer 2)
-- Deleting layer 3 loses nothing: `zantr process` rebuilds it. Corrections live in their own table and are re-applied.

CREATE TABLE IF NOT EXISTS meta (
  key TEXT PRIMARY KEY,
  value TEXT NOT NULL
);

-- ───────────────────────────── 1. Source ─────────────────────────────

CREATE TABLE IF NOT EXISTS source_file (
  id            TEXT PRIMARY KEY,
  path          TEXT NOT NULL UNIQUE,              -- relative to the archive folder; container members use 'box.zip!/a.pdf'
  filename      TEXT NOT NULL,
  container_id  TEXT REFERENCES source_file(id) ON DELETE CASCADE,
  format        TEXT NOT NULL,
  size_bytes    INTEGER NOT NULL,
  modified_at   TEXT,                              -- file-system time, shown for reference only, never used as a publication date
  sha256        TEXT NOT NULL,
  page_count    INTEGER,
  headers       TEXT NOT NULL DEFAULT '{}',        -- JSON: e-mail date, subject and sender, when the file is or came in an e-mail
  status        TEXT NOT NULL CHECK (status IN ('inventoried','processed','partial','failed','unsupported','duplicate','container','missing')),
  status_reason TEXT,
  duplicate_of  TEXT REFERENCES source_file(id) ON DELETE SET NULL,
  first_seen_at TEXT NOT NULL,
  last_seen_at  TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS source_file_sha ON source_file(sha256);
CREATE INDEX IF NOT EXISTS source_file_status ON source_file(status);

CREATE TABLE IF NOT EXISTS issue (
  id               TEXT PRIMARY KEY,
  file_id          TEXT NOT NULL REFERENCES source_file(id) ON DELETE CASCADE,
  ordinal          INTEGER NOT NULL DEFAULT 0,     -- position inside a file that holds several issues
  title            TEXT,
  gist             TEXT,                           -- one line by the AI on what the letter is about; never shown as his words
  issue_number     TEXT,
  publication      TEXT,
  publication_date TEXT,                           -- ISO, padded to the first day when precision is month or year
  date_precision   TEXT NOT NULL DEFAULT 'unknown' CHECK (date_precision IN ('day','month','year','unknown')),
  date_basis       TEXT,                           -- masthead | heading | email_header | filename | charts | folder | manual
  date_text        TEXT,                           -- the exact characters the date was read from
  date_candidates  TEXT NOT NULL DEFAULT '[]',     -- JSON: every date seen, with where it was seen
  date_conflict    INTEGER NOT NULL DEFAULT 0,
  page_count       INTEGER NOT NULL DEFAULT 0,
  word_count       INTEGER NOT NULL DEFAULT 0,
  text_method      TEXT NOT NULL DEFAULT 'none' CHECK (text_method IN ('native','ocr','mixed','none')),
  ocr_confidence   REAL,
  text_hash        TEXT,                           -- hash of normalised text, finds the same issue saved in two formats
  edition_group    TEXT NOT NULL,                  -- copies share a group, named after the one that counts; frequency counts use groups
  status           TEXT NOT NULL DEFAULT 'parsed' CHECK (status IN ('parsed','extracting','extracted','partial','unreadable','failed')),
  flags            TEXT NOT NULL DEFAULT '[]',     -- JSON list of quality flags
  created_at       TEXT NOT NULL,
  updated_at       TEXT NOT NULL,
  UNIQUE (file_id, ordinal)
);
CREATE INDEX IF NOT EXISTS issue_date ON issue(publication_date);
CREATE INDEX IF NOT EXISTS issue_group ON issue(edition_group);

CREATE TABLE IF NOT EXISTS issue_overlap (
  issue_a    TEXT NOT NULL REFERENCES issue(id) ON DELETE CASCADE,
  issue_b    TEXT NOT NULL REFERENCES issue(id) ON DELETE CASCADE,
  kind       TEXT NOT NULL CHECK (kind IN ('same_text','near_copy','overlap')),
  similarity REAL NOT NULL,
  decision   TEXT NOT NULL DEFAULT 'pending' CHECK (decision IN ('pending','same_edition','separate')),
  PRIMARY KEY (issue_a, issue_b)
);

-- What a person said about two issues that look alike. Kept on its own, so it outlives the issues being read again.
CREATE TABLE IF NOT EXISTS copy_decision (
  issue_a    TEXT NOT NULL, issue_b TEXT NOT NULL,   -- the smaller id first
  decision   TEXT NOT NULL CHECK (decision IN ('same_edition','separate')),
  decided_at TEXT NOT NULL,
  PRIMARY KEY (issue_a, issue_b)
);

CREATE TABLE IF NOT EXISTS page (
  id             TEXT PRIMARY KEY,
  issue_id       TEXT NOT NULL REFERENCES issue(id) ON DELETE CASCADE,
  file_id        TEXT NOT NULL REFERENCES source_file(id) ON DELETE CASCADE,
  file_page      INTEGER NOT NULL,                 -- 0-based page inside the file
  number         INTEGER NOT NULL,                 -- 1-based page inside the issue
  printed_number TEXT,                             -- page number printed on the page, when readable
  width          REAL, height REAL,
  text           TEXT NOT NULL DEFAULT '',         -- cleaned reading-order text; passages are exact slices of it
  text_method    TEXT NOT NULL DEFAULT 'none' CHECK (text_method IN ('native','ocr','none')),
  ocr_confidence REAL,
  status         TEXT NOT NULL DEFAULT 'ok' CHECK (status IN ('ok','low_confidence','unreadable','blank')),
  note           TEXT,
  UNIQUE (issue_id, number)
);

CREATE TABLE IF NOT EXISTS section (
  id       TEXT PRIMARY KEY,
  issue_id TEXT NOT NULL REFERENCES issue(id) ON DELETE CASCADE,
  ordinal  INTEGER NOT NULL,
  title    TEXT,
  UNIQUE (issue_id, ordinal)
);

CREATE TABLE IF NOT EXISTS passage (
  rid         INTEGER PRIMARY KEY,                 -- stable row number for the full-text index (survives VACUUM)
  id          TEXT NOT NULL UNIQUE,
  issue_id    TEXT NOT NULL REFERENCES issue(id) ON DELETE CASCADE,
  page_id     TEXT NOT NULL REFERENCES page(id) ON DELETE CASCADE,
  section_id  TEXT REFERENCES section(id) ON DELETE SET NULL,
  ordinal     INTEGER NOT NULL,                    -- reading order across the issue
  kind        TEXT NOT NULL CHECK (kind IN ('heading','paragraph','list','table','caption','footnote','chart_label')),
  text        TEXT NOT NULL,
  char_start  INTEGER NOT NULL,                    -- slice of page.text
  char_end    INTEGER NOT NULL,
  bbox        TEXT,                                -- JSON [x0,y0,x1,y1] in page units
  word_count  INTEGER NOT NULL,
  norm_hash   TEXT NOT NULL,                       -- same wording in other issues shares this hash
  routine     INTEGER NOT NULL DEFAULT 0,          -- read by the extractor and judged to hold nothing to record
  boilerplate INTEGER NOT NULL DEFAULT 0,          -- repeated masthead/disclaimer text, kept but hidden from frequency counts
  UNIQUE (issue_id, ordinal)
);
CREATE INDEX IF NOT EXISTS passage_issue ON passage(issue_id, ordinal);
CREATE INDEX IF NOT EXISTS passage_page ON passage(page_id);
CREATE INDEX IF NOT EXISTS passage_hash ON passage(norm_hash);

CREATE TABLE IF NOT EXISTS chart_asset (
  id              TEXT PRIMARY KEY,
  issue_id        TEXT NOT NULL REFERENCES issue(id) ON DELETE CASCADE,
  page_id         TEXT NOT NULL REFERENCES page(id) ON DELETE CASCADE,
  ordinal         INTEGER NOT NULL,
  bbox            TEXT,                            -- where it sits on the page; the picture is cropped from the original page
  width           INTEGER, height INTEGER,
  sha256          TEXT,
  kind            TEXT NOT NULL DEFAULT 'figure' CHECK (kind IN ('chart','figure','logo')),
  caption_id      TEXT REFERENCES passage(id) ON DELETE SET NULL,
  label_text      TEXT,                            -- text read inside the picture (OCR), not verified
  company_id      TEXT REFERENCES company(id) ON DELETE SET NULL,
  stored_path     TEXT,                            -- set only when the picture cannot be cropped from a page (HTML, e-mail, Word)
  UNIQUE (issue_id, ordinal)
);

-- Charts a letter links to on his own website. The picture itself is not in the archive, but its name says which stock it shows
-- and when it was drawn. That makes it the fullest record of what he was watching.
CREATE TABLE IF NOT EXISTS shown_chart (
  id          TEXT PRIMARY KEY,
  issue_id    TEXT NOT NULL REFERENCES issue(id) ON DELETE CASCADE,
  ordinal     INTEGER NOT NULL,
  passage_id  TEXT REFERENCES passage(id) ON DELETE SET NULL,      -- the paragraph it follows
  symbol      TEXT NOT NULL,
  drawn_on    TEXT,
  is_index    INTEGER NOT NULL DEFAULT 0,                          -- an index, or his own oscillator, and not a stock
  url         TEXT NOT NULL,
  company_id  TEXT REFERENCES company(id) ON DELETE SET NULL,
  UNIQUE (issue_id, ordinal)
);
CREATE INDEX IF NOT EXISTS shown_chart_symbol ON shown_chart(symbol);
CREATE INDEX IF NOT EXISTS shown_chart_company ON shown_chart(company_id);

-- Numbers he reports again and again, read by rule. So far the level of his short-term trading oscillator.
CREATE TABLE IF NOT EXISTS reading (
  id           TEXT PRIMARY KEY,
  issue_id     TEXT NOT NULL REFERENCES issue(id) ON DELETE CASCADE,
  passage_id   TEXT NOT NULL REFERENCES passage(id) ON DELETE CASCADE,
  name         TEXT NOT NULL CHECK (name IN ('oscillator')),
  value        REAL NOT NULL,
  value_text   TEXT NOT NULL,
  char_start   INTEGER NOT NULL, char_end INTEGER NOT NULL,        -- the sentence, inside the passage
  published_on TEXT,
  UNIQUE (issue_id, name)
);

-- His buy areas ("TBA"), read by rule: the price above which a stock is a buy, and how far it has run from there, as he says.
CREATE TABLE IF NOT EXISTS buy_area (
  id           TEXT PRIMARY KEY,
  issue_id     TEXT NOT NULL REFERENCES issue(id) ON DELETE CASCADE,
  passage_id   TEXT NOT NULL REFERENCES passage(id) ON DELETE CASCADE,
  char_start   INTEGER NOT NULL, char_end INTEGER NOT NULL,        -- the sentence, inside the passage
  published_on TEXT,
  symbol       TEXT NOT NULL,
  company_id   TEXT REFERENCES company(id) ON DELETE SET NULL,
  low          REAL, high REAL,                                    -- the area itself, when he writes it
  gain         REAL,                                               -- dollars a share from there, as he says; a loss is negative
  percent      REAL,                                               -- the same in per cent, when he says it that way
  reached      REAL,                                               -- the price it had come to
  short        INTEGER NOT NULL DEFAULT 0,
  closed       INTEGER NOT NULL DEFAULT 0,                         -- he says in the same sentence that it was sold or reduced
  span         TEXT NOT NULL DEFAULT ''                            -- "in just two weeks"
);
CREATE INDEX IF NOT EXISTS buy_area_company ON buy_area(company_id);

-- Documents a person left out because they are no newsletters. Kept by content, so they stay out when the file is read again.
CREATE TABLE IF NOT EXISTS left_out (
  file_id    TEXT NOT NULL,
  text_hash  TEXT NOT NULL,
  title      TEXT, published_on TEXT,
  decided_at TEXT NOT NULL,
  PRIMARY KEY (file_id, text_hash)
);

-- ───────────────────────────── Entities ─────────────────────────────

CREATE TABLE IF NOT EXISTS company (
  id         TEXT PRIMARY KEY,
  name       TEXT,                                 -- as written in the archive; NULL when only a symbol is ever given
  symbol     TEXT NOT NULL,                        -- symbol as printed at the time
  exchange   TEXT,
  valid_from TEXT, valid_to TEXT,                  -- first and last archive date this identity is used
  identity   TEXT NOT NULL DEFAULT 'assumed' CHECK (identity IN ('assumed','confirmed'))
);
CREATE INDEX IF NOT EXISTS company_symbol ON company(symbol);

CREATE TABLE IF NOT EXISTS company_alias (
  company_id TEXT NOT NULL REFERENCES company(id) ON DELETE CASCADE,
  alias      TEXT NOT NULL,
  kind       TEXT NOT NULL CHECK (kind IN ('name','symbol')),
  PRIMARY KEY (company_id, alias, kind)
);

-- What a person said about who is who. Kept by printed symbol and name, so it still holds when everything is read again.
CREATE TABLE IF NOT EXISTS company_decision (
  symbol      TEXT NOT NULL,                       -- as printed; empty when only a name is printed
  name        TEXT NOT NULL,                       -- as printed; empty when only a symbol is printed
  issue_id    TEXT NOT NULL DEFAULT '',            -- set when the answer is about the symbol in one issue only
  same_symbol TEXT, same_name TEXT,                -- the company it belongs to; NULL = a company of its own
  decided_at  TEXT NOT NULL,
  PRIMARY KEY (symbol, name, issue_id)
);

-- One extensible taxonomy. Seeds are search targets only: a seed with no linked record or passage is never shown as Dan's practice.
CREATE TABLE IF NOT EXISTS term (
  id        TEXT PRIMARY KEY,                      -- kind:slug
  kind      TEXT NOT NULL CHECK (kind IN ('setup','indicator','method','regime','market_topic','psychology','cash','lesson','decision','sector','industry','theme')),
  name      TEXT NOT NULL,
  slug      TEXT NOT NULL,
  parent_id TEXT REFERENCES term(id) ON DELETE SET NULL,
  origin    TEXT NOT NULL CHECK (origin IN ('seed','archive','person')),
  sort      INTEGER NOT NULL DEFAULT 1000,
  UNIQUE (kind, slug)
);

-- ───────────────────────────── 2. Extracted ─────────────────────────────

CREATE TABLE IF NOT EXISTS record (
  id             TEXT PRIMARY KEY,
  type           TEXT NOT NULL CHECK (type IN ('trade_report','trade_event','mention','market_note','note')),
  issue_id       TEXT NOT NULL REFERENCES issue(id) ON DELETE CASCADE,
  pass           TEXT NOT NULL,                    -- which extraction pass (or 'person') made it
  headline       TEXT NOT NULL,                    -- short neutral label written by the extractor; generated text, never shown as a quote
  evidence_type  TEXT NOT NULL CHECK (evidence_type IN ('reported','paraphrase','derived','reconstructed','interpretation','unknown')),
  confidence     REAL,                             -- extractor's own confidence; not proof, shown separately from verification
  verification   TEXT NOT NULL DEFAULT 'unverified' CHECK (verification IN ('unverified','quote_matched','person_verified','disputed')),
  status         TEXT NOT NULL DEFAULT 'active' CHECK (status IN ('active','superseded','rejected','held','copy')),    -- copy = read from a second copy of an issue, so it does not count
  held_reason    TEXT,                             -- why a record is kept back from the site (for example: quote not found)
  ambiguity      TEXT,                             -- unresolved ambiguity in plain words
  extraction_id  TEXT REFERENCES extraction(id) ON DELETE SET NULL,
  raw            TEXT NOT NULL,                    -- JSON exactly as extracted; corrections never touch this
  published_on   TEXT,                             -- issue date copied for fast filtering
  created_at     TEXT NOT NULL,
  updated_at     TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS record_issue ON record(issue_id, pass);
CREATE INDEX IF NOT EXISTS record_type ON record(type, status, published_on);

CREATE TABLE IF NOT EXISTS citation (
  id         TEXT PRIMARY KEY,
  record_id  TEXT NOT NULL REFERENCES record(id) ON DELETE CASCADE,
  field      TEXT,                                 -- NULL = supports the record as a whole
  passage_id TEXT REFERENCES passage(id) ON DELETE CASCADE,
  chart_id   TEXT REFERENCES chart_asset(id) ON DELETE CASCADE,
  quote      TEXT NOT NULL,                        -- exact slice of passage.text
  char_start INTEGER, char_end INTEGER,            -- slice inside the passage
  matched    TEXT NOT NULL CHECK (matched IN ('exact','normalised','close','chart')),
  role       TEXT NOT NULL DEFAULT 'supports' CHECK (role IN ('supports','contradicts','qualifies','context')),
  CHECK (passage_id IS NOT NULL OR chart_id IS NOT NULL)
);
CREATE INDEX IF NOT EXISTS citation_record ON citation(record_id);
CREATE INDEX IF NOT EXISTS citation_passage ON citation(passage_id);

CREATE TABLE IF NOT EXISTS record_term (
  record_id TEXT NOT NULL REFERENCES record(id) ON DELETE CASCADE,
  term_id   TEXT NOT NULL REFERENCES term(id) ON DELETE CASCADE,
  basis     TEXT NOT NULL CHECK (basis IN ('his_term','classified')),  -- his own word for it, or our label
  PRIMARY KEY (record_id, term_id)
);
CREATE INDEX IF NOT EXISTS record_term_term ON record_term(term_id);

CREATE TABLE IF NOT EXISTS record_company (
  record_id  TEXT NOT NULL REFERENCES record(id) ON DELETE CASCADE,
  company_id TEXT NOT NULL REFERENCES company(id) ON DELETE CASCADE,
  PRIMARY KEY (record_id, company_id)
);
CREATE INDEX IF NOT EXISTS record_company_company ON record_company(company_id);

-- What one issue says about one position or idea in one stock. Episodes are built from these.
CREATE TABLE IF NOT EXISTS trade_report (
  record_id        TEXT PRIMARY KEY REFERENCES record(id) ON DELETE CASCADE,
  company_id       TEXT REFERENCES company(id) ON DELETE SET NULL,
  symbol_text      TEXT NOT NULL,
  company_text     TEXT,
  direction        TEXT NOT NULL CHECK (direction IN ('long','short','unknown')),
  classification   TEXT NOT NULL CHECK (classification IN ('executed','retrospective','watchlist','hypothetical','planned','recommendation','ambiguous','other','unnamed')),    -- unnamed = he made the trade but does not say in which stock
  reported_state   TEXT NOT NULL CHECK (reported_state IN ('open','closed','partial','unknown')),
  reported_outcome TEXT NOT NULL CHECK (reported_outcome IN ('win','loss','breakeven','unknown')),
  return_text      TEXT, return_pct REAL,          -- only a return he states for the position itself
  profit_text      TEXT, profit_usd REAL,
  fees_text        TEXT, fees_usd REAL,
  capital_text     TEXT, capital_pct REAL,
  risk_text        TEXT,
  account          TEXT NOT NULL DEFAULT 'unknown' CHECK (account IN ('model portfolio','himself','chat room','readers','unknown'))      -- whose position it is
);

CREATE TABLE IF NOT EXISTS trade_event (
  record_id       TEXT PRIMARY KEY REFERENCES record(id) ON DELETE CASCADE,
  report_id       TEXT NOT NULL REFERENCES trade_report(record_id) ON DELETE CASCADE,
  seq             INTEGER NOT NULL,
  type            TEXT NOT NULL CHECK (type IN ('planned_entry','entry','add','partial_exit','exit','initial_stop','stop_move','stop_hit','target','target_hit','reentry','hold','order_cancelled','commentary')),
  executed        TEXT NOT NULL CHECK (executed IN ('yes','no','unknown')),
  date_text       TEXT, event_date TEXT,
  date_precision  TEXT NOT NULL DEFAULT 'unknown' CHECK (date_precision IN ('day','month','year','approximate','unknown')),
  price_text      TEXT, price_low REAL, price_high REAL,   -- equal when he gives one exact price; a range stays a range
  price_approx    INTEGER NOT NULL DEFAULT 0,              -- he wrote "around", "about", "near" …
  price_kind      TEXT NOT NULL DEFAULT 'unknown' CHECK (price_kind IN ('fill','trigger','pivot','limit','stop','target','quote','unknown')),
  quantity_text   TEXT, quantity REAL,
  quantity_unit   TEXT NOT NULL DEFAULT 'unknown' CHECK (quantity_unit IN ('shares','contracts','pct_of_position','pct_of_portfolio','usd','unknown')),
  rationale       TEXT
);
CREATE INDEX IF NOT EXISTS trade_event_report ON trade_event(report_id);

-- Answers to "why did he…" for a position, each with its own citation.
CREATE TABLE IF NOT EXISTS trade_reason (
  id        TEXT PRIMARY KEY,
  report_id TEXT NOT NULL REFERENCES trade_report(record_id) ON DELETE CASCADE,
  question  TEXT NOT NULL CHECK (question IN ('interest','evidence','fundamentals','market_context','sector_context','entry','stop','size','confirmation','warning','hold','add','reduce','stop_change','exit','went_right','went_wrong','his_lesson','learner_lesson')),
  answer    TEXT NOT NULL,
  basis     TEXT NOT NULL CHECK (basis IN ('reported','paraphrase','interpretation')),
  citation_id TEXT REFERENCES citation(id) ON DELETE SET NULL
);
CREATE INDEX IF NOT EXISTS trade_reason_report ON trade_reason(report_id);

CREATE TABLE IF NOT EXISTS mention (
  record_id   TEXT PRIMARY KEY REFERENCES record(id) ON DELETE CASCADE,
  company_id  TEXT REFERENCES company(id) ON DELETE SET NULL,
  symbol_text TEXT NOT NULL,
  company_text TEXT,
  kind        TEXT NOT NULL CHECK (kind IN ('chart_comment','leadership','upside_view','warning','news','performance','market_example','other')),
  stance      TEXT NOT NULL CHECK (stance IN ('bullish','bearish','neutral','mixed','unknown')),
  statement   TEXT NOT NULL,
  level_text  TEXT,                                -- price levels he mentions, as written
  upside_text TEXT                                 -- a stated upside view; a forecast, never a result
);

CREATE TABLE IF NOT EXISTS market_note (
  record_id     TEXT PRIMARY KEY REFERENCES record(id) ON DELETE CASCADE,
  tense         TEXT NOT NULL CHECK (tense IN ('contemporaneous','retrospective','forecast')),
  period_text   TEXT,
  stance        TEXT NOT NULL CHECK (stance IN ('bullish','bearish','neutral','mixed','unknown')),
  what          TEXT NOT NULL,                     -- what was happening
  assessment    TEXT,                              -- what he made of it
  indicators    TEXT NOT NULL DEFAULT '[]',        -- JSON list
  indexes       TEXT NOT NULL DEFAULT '[]',        -- JSON list
  price_volume  TEXT,
  posture       TEXT NOT NULL CHECK (posture IN ('aggressive','defensive','mostly_cash','all_cash','normal','unknown')),
  exposure_text TEXT, exposure_low REAL, exposure_high REAL,   -- unknown exposure stays NULL, it is not zero
  exposure_move TEXT NOT NULL CHECK (exposure_move IN ('increase','decrease','unchanged','unknown')),
  advises_cash  INTEGER NOT NULL DEFAULT 0,
  forecast      TEXT, trigger_text TEXT,
  later         TEXT                               -- what he himself later said happened, when the same passage covers it
);

-- Everything that is a statement rather than a trade, a stock or a market reading.
CREATE TABLE IF NOT EXISTS note (
  record_id     TEXT PRIMARY KEY REFERENCES record(id) ON DELETE CASCADE,
  domain        TEXT NOT NULL CHECK (domain IN ('methodology','decision','psychology','cash','lesson','sector','aggregate_claim','other')),
  kind          TEXT NOT NULL,                     -- tip, warning, rule, rant, advice, action, reentry, definition, criteria … (see ai/schemas.py)
  statement     TEXT NOT NULL,
  speaker       TEXT NOT NULL CHECK (speaker IN ('dan','other','unknown')),
  speaker_name  TEXT,
  tense         TEXT NOT NULL CHECK (tense IN ('contemporaneous','retrospective','general')),
  context       TEXT,
  qualifiers    TEXT,                              -- conditions, negations, "only if" wording
  exceptions    TEXT,
  detail        TEXT NOT NULL DEFAULT '{}'         -- JSON, domain-specific fields
);
CREATE INDEX IF NOT EXISTS note_domain ON note(domain, kind);

-- ───────────────────────────── 3. Derived ─────────────────────────────

CREATE TABLE IF NOT EXISTS episode (
  id               TEXT PRIMARY KEY,
  company_id       TEXT REFERENCES company(id) ON DELETE SET NULL,
  symbol           TEXT NOT NULL,
  direction        TEXT NOT NULL CHECK (direction IN ('long','short','unknown')),
  classification   TEXT NOT NULL CHECK (classification IN ('executed','retrospective')),
  state            TEXT NOT NULL CHECK (state IN ('open_at_last_evidence','closed','partially_exited','unknown')),
  outcome          TEXT NOT NULL CHECK (outcome IN ('win','loss','breakeven','unknown')),
  outcome_basis    TEXT NOT NULL CHECK (outcome_basis IN ('calculated','calculated_range','reported','none','conflict')),
  entry_date       TEXT, entry_precision TEXT NOT NULL DEFAULT 'unknown',
  exit_date        TEXT, exit_precision TEXT NOT NULL DEFAULT 'unknown',
  first_issue_id   TEXT REFERENCES issue(id) ON DELETE SET NULL,
  last_issue_id    TEXT REFERENCES issue(id) ON DELETE SET NULL,
  first_seen_on    TEXT, last_seen_on TEXT,
  quality          TEXT NOT NULL CHECK (quality IN ('full','usable','thin')),
  account          TEXT NOT NULL DEFAULT 'unknown' CHECK (account IN ('model portfolio','himself','chat room','readers','unknown')),
  issues           TEXT NOT NULL DEFAULT '[]'      -- JSON list of plain-word data problems
);
CREATE INDEX IF NOT EXISTS episode_company ON episode(company_id);
CREATE INDEX IF NOT EXISTS episode_entry ON episode(entry_date);

CREATE TABLE IF NOT EXISTS episode_report (
  report_id  TEXT NOT NULL REFERENCES trade_report(record_id) ON DELETE CASCADE,
  episode_id TEXT NOT NULL REFERENCES episode(id) ON DELETE CASCADE,
  linked_by  TEXT NOT NULL CHECK (linked_by IN ('rule','person')),
  reason     TEXT NOT NULL,
  PRIMARY KEY (report_id, episode_id)              -- one report can close a position and open the next one
);
CREATE INDEX IF NOT EXISTS episode_report_episode ON episode_report(episode_id);

-- One real-world event, however many issues repeat it.
CREATE TABLE IF NOT EXISTS episode_event (
  id             TEXT PRIMARY KEY,
  episode_id     TEXT NOT NULL REFERENCES episode(id) ON DELETE CASCADE,
  seq            INTEGER NOT NULL,
  type           TEXT NOT NULL,
  executed       TEXT NOT NULL,
  event_date     TEXT, date_precision TEXT NOT NULL,
  price_low      REAL, price_high REAL, price_text TEXT, price_approx INTEGER NOT NULL DEFAULT 0, price_kind TEXT NOT NULL,
  quantity       REAL, quantity_unit TEXT NOT NULL, quantity_text TEXT,
  rationale      TEXT,
  first_published_on TEXT,
  state_after    TEXT,
  conflict       INTEGER NOT NULL DEFAULT 0,
  implied        TEXT,                              -- set when the price is not in the report itself but follows from an earlier one: his stop, or his plan
  proof_passage  TEXT REFERENCES passage(id) ON DELETE SET NULL,    -- when no report tells of it: the sentence from which it follows, such as "the model is 100% in cash"
  proof_quote    TEXT
);
CREATE INDEX IF NOT EXISTS episode_event_episode ON episode_event(episode_id, seq);

CREATE TABLE IF NOT EXISTS episode_event_source (
  episode_event_id TEXT NOT NULL REFERENCES episode_event(id) ON DELETE CASCADE,
  event_record_id  TEXT NOT NULL REFERENCES trade_event(record_id) ON DELETE CASCADE,
  PRIMARY KEY (episode_event_id, event_record_id)
);
CREATE INDEX IF NOT EXISTS episode_event_source_event ON episode_event_source(event_record_id);

-- Possible but unproven links, kept for a person to decide.
CREATE TABLE IF NOT EXISTS link_candidate (
  id         TEXT PRIMARY KEY,
  report_id  TEXT NOT NULL REFERENCES trade_report(record_id) ON DELETE CASCADE,
  episode_id TEXT NOT NULL REFERENCES episode(id) ON DELETE CASCADE,
  kind       TEXT NOT NULL CHECK (kind IN ('same_position','idea_before_trade')),
  score      REAL NOT NULL,
  reasons    TEXT NOT NULL DEFAULT '[]'
);

-- Person decisions about links survive every rebuild. They are keyed by report pairs, not episode ids.
CREATE TABLE IF NOT EXISTS link_decision (
  report_id       TEXT NOT NULL,
  other_report_id TEXT NOT NULL,
  decision        TEXT NOT NULL CHECK (decision IN ('same','different')),
  reason          TEXT,
  decided_at      TEXT NOT NULL,
  PRIMARY KEY (report_id, other_report_id)
);

CREATE TABLE IF NOT EXISTS episode_metric (
  episode_id TEXT NOT NULL REFERENCES episode(id) ON DELETE CASCADE,
  metric     TEXT NOT NULL,                        -- see analytics/trade_metrics.py
  value      REAL, low REAL, high REAL,
  unit       TEXT NOT NULL,
  inputs     TEXT NOT NULL CHECK (inputs IN ('disclosed','derived','reconstructed','mixed','none')),
  reason     TEXT,                                 -- why value is NULL
  detail     TEXT NOT NULL DEFAULT '{}',
  PRIMARY KEY (episode_id, metric)
);

CREATE TABLE IF NOT EXISTS episode_term (
  episode_id TEXT NOT NULL REFERENCES episode(id) ON DELETE CASCADE,
  term_id    TEXT NOT NULL REFERENCES term(id) ON DELETE CASCADE,
  basis      TEXT NOT NULL CHECK (basis IN ('his_term','classified','market_context')),
  source_record_id TEXT REFERENCES record(id) ON DELETE SET NULL,
  PRIMARY KEY (episode_id, term_id, basis)
);
CREATE INDEX IF NOT EXISTS episode_term_term ON episode_term(term_id);

CREATE TABLE IF NOT EXISTS principle (
  id         TEXT PRIMARY KEY,
  statement  TEXT NOT NULL,
  basis      TEXT NOT NULL CHECK (basis IN ('his_words','synthesised')),
  category_id TEXT REFERENCES term(id) ON DELETE SET NULL,
  made_by    TEXT NOT NULL CHECK (made_by IN ('rule','ai','person')),
  detail     TEXT NOT NULL DEFAULT '{}'
);

CREATE TABLE IF NOT EXISTS principle_member (
  principle_id TEXT NOT NULL REFERENCES principle(id) ON DELETE CASCADE,
  record_id    TEXT NOT NULL REFERENCES record(id) ON DELETE CASCADE,
  relation     TEXT NOT NULL CHECK (relation IN ('supports','variation','exception','contradicts')),
  similarity   REAL,
  PRIMARY KEY (principle_id, record_id)
);
CREATE INDEX IF NOT EXISTS principle_member_record ON principle_member(record_id);

CREATE TABLE IF NOT EXISTS edge (
  src_type TEXT NOT NULL, src_id TEXT NOT NULL,
  rel      TEXT NOT NULL,
  dst_type TEXT NOT NULL, dst_id TEXT NOT NULL,
  basis    TEXT NOT NULL CHECK (basis IN ('documented','derived','inferred')),
  weight   INTEGER NOT NULL DEFAULT 1,
  citation_id TEXT,
  PRIMARY KEY (src_type, src_id, rel, dst_type, dst_id)
);
CREATE INDEX IF NOT EXISTS edge_dst ON edge(dst_type, dst_id);

-- Wording matches found by code, independent of any AI. They say "this passage uses these words", nothing more.
CREATE TABLE IF NOT EXISTS passage_tag (
  passage_id TEXT NOT NULL REFERENCES passage(id) ON DELETE CASCADE,
  term_id    TEXT NOT NULL REFERENCES term(id) ON DELETE CASCADE,
  matched    TEXT NOT NULL,
  char_start INTEGER NOT NULL, char_end INTEGER NOT NULL,
  PRIMARY KEY (passage_id, term_id, char_start)
);
CREATE INDEX IF NOT EXISTS passage_tag_term ON passage_tag(term_id);

CREATE TABLE IF NOT EXISTS passage_symbol (
  passage_id TEXT NOT NULL REFERENCES passage(id) ON DELETE CASCADE,
  symbol     TEXT NOT NULL,
  name       TEXT,
  char_start INTEGER NOT NULL, char_end INTEGER NOT NULL,
  PRIMARY KEY (passage_id, symbol, char_start)
);
CREATE INDEX IF NOT EXISTS passage_symbol_symbol ON passage_symbol(symbol);

CREATE TABLE IF NOT EXISTS synthesis (
  id             TEXT PRIMARY KEY,
  subject_type   TEXT NOT NULL,                    -- term | period | principle | episode
  subject_id     TEXT NOT NULL,
  body           TEXT NOT NULL,                    -- JSON: list of claims, each with citation ids and a label
  model          TEXT NOT NULL,
  prompt_version TEXT NOT NULL,
  evidence_hash  TEXT NOT NULL,                    -- fingerprint of the passages it was written from
  stale          INTEGER NOT NULL DEFAULT 0,
  created_at     TEXT NOT NULL
);

-- ───────────────────────────── Market data ─────────────────────────────

CREATE TABLE IF NOT EXISTS price_series (
  id          TEXT PRIMARY KEY,
  company_id  TEXT REFERENCES company(id) ON DELETE SET NULL,
  symbol      TEXT NOT NULL,
  source      TEXT NOT NULL,
  adjustment  TEXT NOT NULL CHECK (adjustment IN ('unadjusted','split_adjusted','split_and_dividend_adjusted','unknown')),
  timeframe   TEXT NOT NULL DEFAULT '1d',
  first_date  TEXT, last_date TEXT, bars INTEGER NOT NULL DEFAULT 0,
  imported_at TEXT NOT NULL,
  note        TEXT
);

CREATE TABLE IF NOT EXISTS price_bar (
  series_id TEXT NOT NULL REFERENCES price_series(id) ON DELETE CASCADE,
  date      TEXT NOT NULL,
  open REAL, high REAL, low REAL, close REAL, volume REAL,
  PRIMARY KEY (series_id, date)
) WITHOUT ROWID;

CREATE TABLE IF NOT EXISTS corporate_action (
  id         TEXT PRIMARY KEY,
  symbol     TEXT NOT NULL,
  company_id TEXT REFERENCES company(id) ON DELETE SET NULL,
  date       TEXT NOT NULL,
  kind       TEXT NOT NULL CHECK (kind IN ('split','reverse_split','dividend','rename','delisting','merger')),
  ratio      REAL,                                 -- new shares per old share: 2.0 for a 2-for-1 split
  new_symbol TEXT,
  source     TEXT NOT NULL
);

-- ───────────────────────────── Learning ─────────────────────────────

CREATE TABLE IF NOT EXISTS learning_item (
  id          TEXT PRIMARY KEY,
  kind        TEXT NOT NULL CHECK (kind IN ('flashcard','quiz','scenario','chart')),
  topic_id    TEXT REFERENCES term(id) ON DELETE SET NULL,
  topic       TEXT NOT NULL,                       -- plain topic label for filters
  prompt      TEXT NOT NULL,                       -- JSON shown before answering; must contain nothing dated after the cutoff
  answer      TEXT NOT NULL,                       -- JSON sent only after the learner answers
  cutoff_date TEXT,
  made_by     TEXT NOT NULL CHECK (made_by IN ('template','ai')),
  source_type TEXT NOT NULL, source_id TEXT NOT NULL,
  status      TEXT NOT NULL DEFAULT 'active' CHECK (status IN ('active','retired'))
);
CREATE INDEX IF NOT EXISTS learning_item_kind ON learning_item(kind, status);

CREATE TABLE IF NOT EXISTS learning_state (
  item_id       TEXT PRIMARY KEY,                  -- kept even when an item is rebuilt; ids are stable
  seen          INTEGER NOT NULL DEFAULT 0,
  correct       INTEGER NOT NULL DEFAULT 0,
  ease          REAL NOT NULL DEFAULT 2.5,
  interval_days REAL NOT NULL DEFAULT 0,
  due_on        TEXT,
  lapses        INTEGER NOT NULL DEFAULT 0,
  last_seen_at  TEXT
);

CREATE TABLE IF NOT EXISTS learning_attempt (
  id        INTEGER PRIMARY KEY,
  item_id   TEXT NOT NULL,
  at        TEXT NOT NULL,
  response  TEXT NOT NULL,
  correct   INTEGER,                               -- NULL when the exercise has no single right answer
  grade     INTEGER
);

-- ───────────────────────────── Processing, review, audit ─────────────────────────────

CREATE TABLE IF NOT EXISTS run (
  id          TEXT PRIMARY KEY,
  command     TEXT NOT NULL,
  started_at  TEXT NOT NULL,
  finished_at TEXT,
  status      TEXT NOT NULL CHECK (status IN ('running','done','failed','stopped')),
  versions    TEXT NOT NULL DEFAULT '{}',
  counts      TEXT NOT NULL DEFAULT '{}'
);

CREATE TABLE IF NOT EXISTS run_log (
  id      INTEGER PRIMARY KEY,
  run_id  TEXT REFERENCES run(id) ON DELETE CASCADE,
  at      TEXT NOT NULL,
  level   TEXT NOT NULL CHECK (level IN ('info','warn','error')),
  stage   TEXT NOT NULL,
  unit_id TEXT,
  message TEXT NOT NULL,
  context TEXT NOT NULL DEFAULT '{}'
);
CREATE INDEX IF NOT EXISTS run_log_run ON run_log(run_id, id);

-- Checkpoints. A unit is skipped when its input hash and version match a finished row.
CREATE TABLE IF NOT EXISTS checkpoint (
  stage       TEXT NOT NULL,
  unit_id     TEXT NOT NULL,
  version     TEXT NOT NULL,
  input_hash  TEXT NOT NULL,
  status      TEXT NOT NULL CHECK (status IN ('done','failed')),
  attempts    INTEGER NOT NULL DEFAULT 1,
  error       TEXT,
  duration_ms INTEGER,
  updated_at  TEXT NOT NULL,
  PRIMARY KEY (stage, unit_id)
);
CREATE INDEX IF NOT EXISTS checkpoint_status ON checkpoint(stage, status);

-- Every AI call, with the untouched response.
CREATE TABLE IF NOT EXISTS extraction (
  id             TEXT PRIMARY KEY,
  issue_id       TEXT NOT NULL REFERENCES issue(id) ON DELETE CASCADE,
  pass           TEXT NOT NULL,
  chunk          INTEGER NOT NULL,
  provider       TEXT NOT NULL,
  model          TEXT NOT NULL,
  prompt_version TEXT NOT NULL,
  schema_version TEXT NOT NULL,
  input_hash     TEXT NOT NULL,
  response       TEXT NOT NULL,
  accepted       INTEGER NOT NULL DEFAULT 0,
  held           INTEGER NOT NULL DEFAULT 0,
  input_tokens   INTEGER, output_tokens INTEGER,
  created_at     TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS extraction_issue ON extraction(issue_id, pass, chunk);

CREATE TABLE IF NOT EXISTS pending_batch (
  id         TEXT PRIMARY KEY,                     -- provider batch id, so an interrupted run can pick up its results
  provider   TEXT NOT NULL,
  model      TEXT NOT NULL,
  requests   TEXT NOT NULL,                        -- JSON {custom_id: {issue_id, pass, chunk, input_hash}}
  created_at TEXT NOT NULL,
  status     TEXT NOT NULL CHECK (status IN ('submitted','collected','failed'))
);

CREATE TABLE IF NOT EXISTS review_item (
  id         TEXT PRIMARY KEY,
  kind       TEXT NOT NULL CHECK (kind IN ('date','duplicate','unreadable','link','conflict','anomaly','quote','identity','extraction_failed','correction_orphaned')),
  severity   TEXT NOT NULL CHECK (severity IN ('high','medium','low')),
  subject_type TEXT NOT NULL, subject_id TEXT NOT NULL,
  message    TEXT NOT NULL,
  detail     TEXT NOT NULL DEFAULT '{}',
  status     TEXT NOT NULL DEFAULT 'open' CHECK (status IN ('open','resolved','dismissed')),
  resolution TEXT,
  created_at TEXT NOT NULL,
  closed_at  TEXT
);
CREATE INDEX IF NOT EXISTS review_item_open ON review_item(status, severity);

-- Corrections are replayed after every reprocess. The old value stays readable for ever.
CREATE TABLE IF NOT EXISTS correction (
  id          TEXT PRIMARY KEY,
  target_type TEXT NOT NULL,                       -- record | issue | company | chart_asset
  target_id   TEXT NOT NULL,
  field       TEXT NOT NULL,
  old_value   TEXT, new_value TEXT,                -- JSON
  reason      TEXT NOT NULL,
  created_at  TEXT NOT NULL,
  undone_at   TEXT
);
CREATE INDEX IF NOT EXISTS correction_target ON correction(target_type, target_id);

CREATE TABLE IF NOT EXISTS ask_thread (
  id         TEXT PRIMARY KEY,
  title      TEXT NOT NULL,
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS ask_message (
  id         TEXT PRIMARY KEY,
  thread_id  TEXT NOT NULL REFERENCES ask_thread(id) ON DELETE CASCADE,
  role       TEXT NOT NULL CHECK (role IN ('reader','archive')),
  body       TEXT NOT NULL,                        -- JSON
  created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS ask_message_thread ON ask_message(thread_id, created_at);

-- ───────────────────────────── Full-text search ─────────────────────────────

CREATE VIRTUAL TABLE IF NOT EXISTS passage_fts USING fts5(text, content='passage', content_rowid='rid', tokenize='porter unicode61');
CREATE TRIGGER IF NOT EXISTS passage_ai AFTER INSERT ON passage BEGIN
  INSERT INTO passage_fts(rowid, text) VALUES (new.rid, new.text);
END;
CREATE TRIGGER IF NOT EXISTS passage_ad AFTER DELETE ON passage BEGIN
  INSERT INTO passage_fts(passage_fts, rowid, text) VALUES ('delete', old.rid, old.text);
END;
CREATE TRIGGER IF NOT EXISTS passage_au AFTER UPDATE OF text ON passage BEGIN
  INSERT INTO passage_fts(passage_fts, rowid, text) VALUES ('delete', old.rid, old.text);
  INSERT INTO passage_fts(rowid, text) VALUES (new.rid, new.text);
END;

CREATE VIRTUAL TABLE IF NOT EXISTS record_fts USING fts5(record_id UNINDEXED, body, tokenize='porter unicode61');
