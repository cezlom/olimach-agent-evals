# Olimach Agent Evals

An evaluation harness for the production AI agents behind Olimach
(olimach.com.br), my AI + industrial automation brand. The agents handle
real workflows — DM replies, video script/storyboard checks, content rules —
and this project measures whether they actually follow the rules I set,
instead of relying on impressions.

## What's here

- `dataset.jsonl` — 100 test cases drawn from real production rules, not
  invented examples: DM code handling, narration vs. on-screen naming
  ("Olimáqui" spoken, "Olimach" on screen), sources never appearing in the
  video itself, CTA format, duration limits, out-of-scope refusal, and
  credential/prompt guardrails.
- `score.py` — a dependency-free Python scorer. Cases with
  `expected_contains` / `expected_not_contains` are checked automatically;
  judgment cases are flagged for manual review, never auto-approved.

## Dataset at a glance

![Eval cases by category](dataset-by-category.png)

![Scoring coverage](scoring-coverage.png)

36 of the 100 cases are checked automatically by the scorer; the other 64
are judgment cases flagged for manual review. Agent pass-rate charts will
land here after the first real run — no results are claimed before that.

## How to run

1. Generate `outputs.jsonl`, one line per case: `{"id": "dm-01", "output": "..."}`
2. `python3 score.py dataset.jsonl outputs.jsonl`

## Status and next steps

Work in progress, started December 2026. The dataset and scorer are ready
and tested; no agent run has been scored yet, so there are no results to
claim. Next, in order:

1. Run the script/storyboard-check cases (40 of 100) against the real agent
   flow; record pass rate, latency and cost.
2. One prompt change, re-run the same cases, report before/after.
3. Add the DM/comment triage cases once the first loop is measured.

## Why

"LLM evaluation" is easy to claim and hard to show. This repo is the
evidence trail: real rules, real cases, measured changes.
