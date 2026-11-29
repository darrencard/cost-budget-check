# Changelog

## 0.7.1, 2026-11-29

- Models are named by list price (output rate, then input rate, from the pricing table), not by price per unit. Caching pulls price per unit down, so Dacard's build check called a lightly used Sonnet 4.5 "the large model" over a heavily cached Opus 5.5. `cost_check.json` gains `list_rate` per model; a result without it falls back to price per unit.
- A project title that starts with "The" no longer prints "Review the The build system work".
- 3 tests. The sample's JSON gains `list_rate`; its page and Markdown are unchanged.

## 0.7.0, 2026-11-29

- Run records priced from their own cache-write split: a record whose usage carries `cache_creation.ephemeral_5m_input_tokens` and `ephemeral_1h_input_tokens` prices each at its own rate; a split that does not add up to `cache_creation_input_tokens` is refused. Records without the split still follow `--run-records-cache-ttl`. The read note says which rule priced how many records.
- `tools/transcripts_to_run_records.py` turns Claude Code session transcripts (subagents included) into run records, one per merged pull request, with the split, plus a tasks CSV per window. 5 tests in `tools/`.
- Why: Dacard's own build check (2026-11-23..29) had 60.2% of its cache-write tokens on the five-minute cache; one flag for all of them overpriced the week.
- 2 tests.

## 0.6.0, 2026-11-29

- `--prompt-version FEATURE=LABEL` and `--prior-prompt-version FEATURE=LABEL` name the prompt or system prompt version in each window; a change prints as its own line under "What moved cost per task", beside the usage part. `--prior-prompt-version` needs `--prior-window`.
- Why: a preliminary study (Nov 2026, one model, 295 sessions) changed only the framing in the prompt and saw turns per task rise on both tasks while one task's fix stayed identical. Wording is a cost driver, like a model or harness change.
- 2 tests.

## 0.5.0, 2026-11-29

- Human review time per task: an optional `review_minutes` column in the tasks file (minutes people spent reviewing and correcting those tasks, as recorded, never estimated) prints review time per task and per task that worked, beside cost per task, with the period before. It has no budget line, is never converted to money and never changes a status. Ledger rows `<feature>.review_per_task`, `.review_per_success`, `.prior.review_per_task`.
- Why: a cheaper configuration can move work onto reviewers (Vercel's software factory scorecard, 14 Sep 2026, illustrative example: $240 to $180 of spend, 6 to 10 hours of review for the same 12 accepted tasks).
- The demo's tasks file carries review minutes for quote follow-up. 4 tests.

## 0.4.0, 2026-11-29

- What moved cost per task: with `--prior-window` and tasks counted in both windows, the change in cost per task splits into two parts that add up exactly: AI usage per task at the old price, and AI price per unit at the new usage. Each part has a ledger row (`<feature>.change.usage`, `.change.price`, `.change.total`). The page shows it as "What moved it" under each project's lines; the Markdown twin as "What moved cost per task".
- Model change on its own line: a model that ran in one window and not the other is named with the day it started (the Acme sample: the large model from 2026-11-08). Every model row prints the dates it ran.
- `--harness FEATURE=LABEL` and `--prior-harness FEATURE=LABEL` name the agent harness that made the calls; a change prints as its own line. `--prior-harness` needs `--prior-window`.
- Why: an operator's account (Uber Engineering, 27 Aug 2026) holds the model fixed to read a cost change and shows one model costing $2.22 or $0.94 per review on two harnesses. A blended price per token hides both.
- 7 tests. The sample regenerates byte for byte.

## 0.3.5, 2026-11-27

- 12px floor: every label on the page (the header, the next step, who decides and who owns it, status lines, section labels, the figures table, owner names and due dates) renders at 12px or more. The page raises any smaller size in the vendored template and svgkit to 12px as it inlines them (was 11px), 11.5px text included; the vendored files are unchanged. A test checks no font size under 12px in the page CSS.
- Dates never break: every ISO date in the page's text (headings, intro, figure lines) is held on one line with `white-space: nowrap`, so a narrow screen never splits one at a hyphen. A test checks every date on the sample.
- Plain words: the README defines a bet once, under its opening line ("A bet is a project you expect to move a number; its bar is the target its landing brief sets."), and SKILL.md tells Claude to use the user's word, project or bet, while the record key stays `bet`. A test checks no other README or SKILL.md prose says bet or bar.

## 0.3.4, 2026-11-27

- Full column: the heading, the intro, the next step, section text and captions run the full width of the content column, the same width as the scorecard frame (the site's rule since 2026-11-25). The page's own CSS drops its caps on text (the heading's 22ch and the folds' 80ch) and overrides the vendored template's 62ch intro and svgkit's 76ch caption after their rules, so neither hash-pinned file changes. The heading balances its lines; text breaks with `text-wrap: pretty`. A test checks the page CSS caps no text and the sample carries the override.

## 0.3.3, 2026-11-27

- The picture is scorecard rows in the grammar of the /update outcome scorecard, drawn with svgkit 1.2.0 (vendored byte-identical, pinned at landing-loop 78784ef). One frame, one row per budget line (AI usage per task, AI price per unit, cost per task): paired bars, budget grey above actual ink, each row on its own scale, the part over budget hatched; the figure `budget → actual · over` (`9,000 → 10,300 · +14.4%`); the contract's words, OVER BUDGET in ink or WITHIN BUDGET muted, as text. Then one row per model, its share of the budget against its cost, on one scale for the models. Geist Mono 12px for labels, figures and words, Geist 14px for names; no text inside any picture. The wide and phone SVG variants and the card around them are gone.
- `cost_check.json` gains `budget` and `budget_display` per model (its token share of the budget, a ledger row), so every bar the page draws prints its figure. The `cost` key of the project file is unchanged.
- The budget word under the heading is plain mono text, not a boxed chip.
- README and SKILL.md use plain words: project, the project file, and the landing brief defined once as a one-page plan. SKILL.md tells Claude to use the user's own word if they say bet. Keys, file names and flags are unchanged.
- Tests: no text inside an SVG, no picture with a viewBox, every frame font size 12 or 14px, no box inside the frame, no legacy svgkit primitive (rendered with DeprecationWarning as an error), one frame with one row per line and model, each figure line printed exactly, a unique hatch id per bar, the aria-label equal to the verdict.

## 0.3.2, 2026-11-27

- The HTML page follows the Landing Loop sample anatomy: the shared header (mark, DACARD, skill, date, version, blue Illustrative tag), the verdict as the heading ("Quote drafting is $1.89 over its cost budget, and the large model drives the largest part."), the budget word, the signature picture, one next step with the brief's decider in brass and a due date, then each line against the budget beside where the money went, in two columns. Model ids, line keys, files, flags, the record key and the evidence ledger fold under "For your engineers".
- The signature picture: each budget line (AI usage per task, AI price per unit, cost per task) as a bar against its budget notch, the part over hatched, an open dot for the period before, and the cost over budget split by model with the largest part in ink. A 720 wide variant for desktop and a 340 wide one for phones; labels are 11px mono, so the old page's small track labels are gone; the aria-label states the verdict. Drawn with svgkit, vendored byte-identical from landing-loop and pinned in `scripts/vendor/VENDORED.json` under `landing-loop`.
- Public copy in plain words, on the page and in the Markdown twin: project, AI usage per task, AI price per unit, cheaper repeat reads, the landing brief defined at first use. Models are named by price: the dearest is "the large model" (`vendor-a/xl` in the sample), and its id prints only for engineers. The record's words and keys are unchanged.
- The Illustrative tag is blue (#74A5DA), not grey.
- `cost_check.json` gains `decides` per feature, from the brief, so the next step names who decides.
- Tests: the picture draws only printed figures, states the verdict in its aria-label, and the page paints no status colour; brass is only who decides; public copy uses the plain words and no model id; the vendored svgkit matches its pin.
- Fix round 2: no text under 11px at any width. The vendored template and svgkit stay byte-identical; `floor_fonts` raises their smaller sizes to 11px as the page is built, and on phones the picture's panel gives the 340 wide variant its full width so its labels never shrink. The header prints the plain name, "Cost budget check"; the code name prints only for engineers. Tests: no font size under 11px in the page's CSS, the header's name, and no "record", "bet", "the bar", "PRD", "ARR" or "tokens" in public copy.

## 0.3.1, 2026-11-26

- README: install through the Landing Loop bundle (`/plugin marketplace add darrencard/landing-loop`, then `/plugin install cost-budget-check@landing-loop`), with the paste-in prompt kept for a standalone install.
- README: the repository is public, so the private-until-review notes are gone, and the loop is counted as eleven skills plus the Product & Technology Leader Report.
- README: one trademark line for Claude and Claude Code.
- README: the plugin lines point at the landing-loop marketplace, not this repository's own.
- No change to what the skill computes. The version in the sample record's `tool` field moves with the release.
- The `--demo` fixture is relabelled as a second, smaller fixture: its features are now `visit-notes` and `quote-follow-up`, so it cannot be read as the quote-drafting bet in the sample. Its next step is decided by the Head of Product, Quoting squad.
- The page names each feature by its brief's title ("Quote drafting"), not its slug; the slug stays in the evidence ledger. `cost_check.json` gains a `title` per feature; the `cost` key of the record is unchanged.
- Text selection and the focus ring print in ink, not the template's green.
- Python 3.11 or later. The entry scripts check the version first and stop with a plain message on anything older.
