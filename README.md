# Olimach Agent Evals

Evaluations for the AI agents behind [Olimach](https://olimach.com.br)'s short-video
pipeline (AI + industrial automation content in Brazilian Portuguese), built from
production data instead of invented examples.

The pipeline has two agents and a gate:

```
request ──▶ producer agent ──▶ proposal ──▶ review ──approve──▶ render ──▶ delivered MP4
              (script, storyboard)      │  (owner or Muse,           │
                                        │   an AI assistant           └─ defects found after delivery
                                        └──adjust + comment── back to the producer
```

This repo answers two questions with the logs of December 2026:

1. **How good is the producer agent?** Every proposal it made and every review decision
   it got, coded by failure type, with real cost and latency per run.
   → [`results/production-replay.md`](results/production-replay.md)
2. **Can a model do the review?** A checker eval built from real approved storyboards
   plus injected copies of the defects the reviewer actually caught, run on two models
   and two prompt versions.
   → [`results/checker-eval.md`](results/checker-eval.md)

## Results at a glance

**Production replay**: 59 video requests, 178 review decisions, 246 agent runs (08–24/12/2026).

![First-pass approval](results/charts/first-pass.svg)

- 55% of scripts and 69% of storyboards were approved on the first try.
- 46 of 64 send-backs (72%) include a producer failure. The most common one is rewriting
  an approved script instead of copying it (`VERBATIM`, 41% of producer failures), often
  together with invented facts.
- 18 send-backs (28%) were not the agent's fault: the request form cut the brief at
  600/1,500 characters, or the reviewer changed a rule after the proposal was made.
- 5 defects reached the delivered MP4, all the same kind: the text-to-speech voice said
  "Olimac". At least one was already misspelled in the approved storyboard (a text check
  catches it); in another the text was right and only an audio check would have caught it.
- Median cost per delivered video: US$ 7.38 (list price, all agent runs for the request).

![Producer failures](results/charts/producer-failures.svg)

**Checker eval**: 126 cases, 42 real approved storyboards plus 84 copies with one
injected defect each. Claude Haiku 5.5 and Sonnet 5.5, prompts v1 and v2.

- Every run catches 98–99% of the injected defects (82–83 of 84).
- Scored against the reviewer's decisions, the runs also send back 36–69% of the
  storyboards the reviewer approved. Of the 25 approved storyboards that at least two
  runs sent back, the audit found that 12 break a rule that was already in force: a source
  on screen, "Olimach" written in the narration, words swapped in a script approved word
  for word. One of the 12 later reached the delivered MP4 with that defect. The other 13:
  9 judgment calls, 3 false alarms, and 1 rule that started after the approval.
- After the audit, Sonnet 5.5 sends back 1 of 20 good storyboards and catches 11–13 of
  the 13 rule breaks the audit found. Haiku 5.5 costs a tenth as much but sends back 30–40%
  of good storyboards.
- The longer step-by-step prompt (v2) is not better than v1.
- A review costs US$ 0.02–0.03 with Sonnet and US$ 0.002 with Haiku (list price), against
  a median of 50 minutes of reviewer time per review round.

![Checker, best run after audit](results/charts/checker-best.svg)

## Repository

```
CODEBOOK.md                     failure codes used to label every send-back
data/production/
  rounds.jsonl                  one row per review decision, with comment, codes, timing
  runs.jsonl                    one row per producer agent run: model, time, cost, tokens
  requests.jsonl                one row per video request
  codes.json                    the labels, keyed by request@time (source of truth)
data/checker/cases.jsonl        checker eval: real approved storyboards + injected defects
data/checker/audit.json         audit of the approved storyboards the checker sent back
data/legacy/                    v1 dataset (kept for its rule notes; see its README)
evals/
  run_checker.py                runs a model on the checker cases (OpenAI-compatible API or claude CLI)
  score.py                      scorer: verdict metrics, string checks, exit code for CI
  prompts/                      rules.md + checker prompt v1 and v2
analysis/                       report generators (production replay, checker comparison)
tools/                          exporters that read the private panel data and write data/
results/                        reports, charts and raw checker outputs
tests/                          unit tests for the scorer, the defect injection and the scrubbing
```

Everything is Python standard library. No dependencies.

## Reproduce

```bash
python3 -m unittest discover -s tests          # tests
python3 analysis/production_report.py          # rebuilds results/production-replay.md
python3 analysis/checker_report.py             # rebuilds results/checker-eval.md

# score a run
python3 evals/score.py data/checker/cases.jsonl results/checker/sonnet-5.5_v2.jsonl

# run a model on the checker cases
python3 evals/run_checker.py --backend claude-cli --model claude-sonnet-5-5 \
    --prompt evals/prompts/checker-v2.md --out results/checker/my-run.jsonl
OPENROUTER_API_KEY=... python3 evals/run_checker.py --backend openai \
    --model anthropic/claude-sonnet-5.5 --prompt evals/prompts/checker-v2.md --out ...
```

`tools/export_production.py` and `tools/build_checker_cases.py` regenerate `data/` from
the private panel export, which is not in the repo. The exported data is scrubbed: no
Drive links, e-mails, local paths or phone numbers, and requests from other clients are
excluded.

## Method notes

- **Labels come from the reviewer's own words.** Each send-back keeps its comment next to
  its codes, so any label can be checked or recoded. A code is assigned only when the
  comment states the problem.
- **Not every send-back is a model failure.** Truncated input, rule changes and creative
  direction changes are coded separately and kept out of the producer's failure rate.
- **Injected defects mirror real ones.** Each checker negative is a real approved
  storyboard with exactly one defect of a type that appears in the production data
  (spoken name written "Olimach", wrong CTA, invented fact, sped-up voice, ...). That
  makes the ground truth exact, and it also makes the task easier than real review,
  where proposals often had several problems at once.
- **Disagreements are audited, not assumed.** When the checker sends back a storyboard
  the reviewer approved, the case is checked against its reference and the date the rule
  started; the decision and the quote are in `data/checker/audit.json`. Results are
  reported both against the reviewer's decisions and after the audit.
- **No result without a run.** Every number in `results/` is computed from committed
  files by a script in `analysis/`, and CI checks that the reports regenerate unchanged.

## Limitations

One brand, one producer setup, three weeks of data. Each model answered each case once.
The audit was done once, not by independent raters; it is a file so it can be disputed.
The panel keeps only the latest version of each proposal, so rejected texts are known
only through the reviewer's description. Costs are list prices reported by the CLI, not
invoices.

## History

v1 (18/12/2026) had 100 hand-written scenario cases and a results file whose outputs
were rebuilt from the answer key rather than produced by an agent. Those results were
withdrawn in v2; see [`data/legacy/README.md`](data/legacy/README.md).
