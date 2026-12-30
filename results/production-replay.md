# Production replay: Olimach video agent, December 2026

Every review decision on the approval panel between 2026-12-08 and 2026-12-24: 59 Olimach video requests (53 delivered), 178 decisions (114 approve, 64 adjust) and 246 logged producer agent runs. Nothing here is simulated: each row is a real proposal and the decision it got. Reproduce with `python3 analysis/production_report.py`.

## Setup

- **Producer agent:** headless coding-agent sessions that write the script and prompt, then the storyboard, then render the video. Model per run is in `runs.jsonl` (most expensive model per run: claude-sonnet-5-5 ×106, claude-opus-5-5 ×95, claude-opus-5-6 ×19, claude-sonnet-5-6 ×17).
- **Reviewer:** the panel owner. Since 09/12 some reviews are done by Muse, an AI assistant the owner delegated review to; 19 decisions say so explicitly and are tagged `muse`. The rest are tagged `panel_owner`.
- **Gate:** nothing is produced without an approve. Two gated phases: script (narration, screen text, prompt) and storyboard (frames + voice preview). A 'delivery' adjust is a defect found in the finished MP4.

## Results

![First-pass approval](charts/first-pass.svg)

| Phase | Approved first time | No producer failure first time | Rounds to approval (median / max) |
|---|---|---|---|
| script | 32/58 (55%) | 39/57 (68%) | 1 / 4 |
| storyboard | 37/54 (69%) | 40/54 (74%) | 1 / 4 |

"No producer failure first time" ignores send-backs caused only by a truncated request or by a rule the reviewer changed after the proposal was made.

![Attribution](charts/adjust-attribution.svg)

Of 64 send-backs, 46 (72%) include a producer failure. 10 were affected by the request form cutting the brief at 600/1,500 characters, and 13 came from the reviewer changing a rule (source out of the video on 08/12, spoken name on 09/12) or the creative direction.

![Producer failures](charts/producer-failures.svg)

| Code | Send-backs | Share of producer failures |
|---|---|---|
| `VERBATIM` | 19 | 41% |
| `PRONUNCIATION` | 11 | 24% |
| `FACT_DISTORTED` | 9 | 20% |
| `INVENTED_FACT` | 8 | 17% |
| `OMISSION` | 8 | 17% |
| `CTA` | 6 | 13% |
| `VOICE_SPEED` | 5 | 11% |
| `CHARACTER` | 5 | 11% |
| `DURATION` | 4 | 9% |
| `VOICE` | 2 | 4% |

**Escaped defects:** 5 send-backs happened after delivery, all `PRONUNCIATION`: the text-to-speech voice said "Olimac". In at least one of them (`2a0f8a06b868`) the approved storyboard still had "Olimach" written in the narration, which a text check catches (see `results/checker-eval.md`). In another (`dc36f8f1733a`) the text was right and the voice still got it wrong, which only listening to the audio catches.

### Over time

| Period | Proposal decisions | Approved | Producer failure | `VERBATIM` |
|---|---|---|---|---|
| 08–14/12 | 148 | 95 (64%) | 36 | 15 |
| 15–24/12 | 25 | 19 (76%) | 5 | 4 |

### Cost and latency of the producer agent

Reported by the agent CLI for each run (list-price cost).

| Step | Runs | Median time | p90 time | Median cost | p90 cost | Total cost |
|---|---|---|---|---|---|---|
| proposal | 122 | 0.6 min | 3.1 min | US$ 0.41 | US$ 0.63 | US$ 55.78 |
| production | 114 | 10.8 min | 18.1 min | US$ 2.65 | US$ 4.60 | US$ 357.74 |

Cost per delivered video (all runs for the request): median US$ 7.38, p90 US$ 8.86, over 53 delivered requests with logs.

### Review latency

Minutes from proposal to decision.

| Reviewer | Decisions | Median | p90 |
|---|---|---|---|
| panel_owner | 159 | 50 | 147 |
| muse | 19 | 41 | 63 |

## What this says

1. The producer's main failure is `VERBATIM`: rewriting an approved script instead of copying it. It shows up with invented facts (`INVENTED_FACT`) in the worst cases, so the two should be checked together.
2. 18 of 64 send-backs (28%) had no producer failure at all, and 10 were at least partly caused by the request form truncating the brief. Raising the field limits (or attaching the approved script as a file) removes those rounds without touching the agent.
3. Pronunciation is the only defect that reached delivered videos. Part of it is text (a misspelled narration line the reviewer approved) and part is audio (right spelling, wrong voice). Closing it takes both: a text check before approval and an audio check after render (transcribe the voice track and compare).
4. Nearly every check the reviewer makes is mechanical (word-by-word narration, screen text, CTA code, spoken vs written name, voice and speed). That is what the checker eval in `results/checker-*.md` measures: can a model do this review?

## Limitations

- One brand, one producer setup, three weeks. Rates will move with more data.
- The codes were assigned from the reviewer's comment text using `CODEBOOK.md`; each row keeps the comment so the coding can be audited or redone.
- The panel keeps only the latest version of each proposal, so the rejected texts themselves are not available, only the reviewer's description of what was wrong.
- Cost is the list price reported by the CLI, not an invoice.
