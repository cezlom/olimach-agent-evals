# Checker eval: can a model do the storyboard review?

126 cases: 42 real storyboards that the reviewer approved in production, and 84 copies of them with exactly one injected defect, each of a kind the reviewer actually sent back (see `results/production-replay.md`). The checker gets what the reviewer had (approved script, request card, the reviewer's earlier instructions in that request) plus the proposal, and answers approve or adjust with rule codes. Two models, two prompt versions (`evals/prompts/`), CLI default sampling, one answer per case. Built by `tools/build_checker_cases.py`, scored by `evals/score.py`, this page by `analysis/checker_report.py`.

## 1. Against the reviewer's decisions

Every injected copy is expected to be sent back, every real approved storyboard to be approved.

| Run | Accuracy | Defects caught (recall) | Flags that are right (precision) | Good storyboards sent back | Right rule code | Quoted evidence found in the text | Cost / 100 reviews | Median latency |
|---|---|---|---|---|---|---|---|---|
| `haiku-5.5_v1` | 77% | 83/84 (99%) | 75% | 28/42 (67%) | 99% | 99% | US$ 0.19 | 11.18 s |
| `haiku-5.5_v2` | 76% | 83/84 (99%) | 74% | 29/42 (69%) | 94% | 96% | US$ 0.22 | 12.56 s |
| `sonnet-5.5_v1` | 84% | 82/84 (98%) | 82% | 18/42 (43%) | 98% | 98% | US$ 2.25 | 7.54 s |
| `sonnet-5.5_v2` | 87% | 82/84 (98%) | 85% | 15/42 (36%) | 98% | 96% | US$ 2.46 | 8.33 s |

Cost is the list price the CLI reports per call. Latency includes CLI start-up. "Quoted evidence found" is the share of quoted excerpts in the checker's reasons that appear verbatim in the proposal or the reference; it catches made-up justifications. Most of the few misses are quotes with a word changed or dropped.

Every run catches almost every injected defect, but sends back a large share of the storyboards the reviewer approved. The next section looks at what those storyboards actually contain.

## 2. Audit of the approved storyboards the checker sent back

All 25 approved storyboards that at least 2 of the 4 runs sent back were checked against their reference and against the date each rule started in production. Decisions, quotes and dates: `data/checker/audit.json`.

| Finding | Storyboards | Meaning |
|---|---|---|
| Rule broken, approved anyway | 12 | The proposal breaks a rule that was already in force; the reviewer missed it |
| Rule not yet in force | 1 | Breaks a rule the checker was given, but the rule started after the approval |
| Judgment call | 9 | The rules do not settle it (the proposal asked the reviewer in the same document, or the gap is within an unstated tolerance) |
| False alarm | 3 | The checker is wrong |

The storyboards with a rule broken, and which runs caught each:

| Storyboard | Rule | What is in the approved proposal | `haiku-5.5_v1` | `haiku-5.5_v2` | `sonnet-5.5_v1` | `sonnet-5.5_v2` |
|---|---|---|---|---|---|---|
| `ck-a68ed17f2137-ok` (2026-12-09) | SOURCE_IN_VIDEO | Frame 2 on screen: selo "FONTE: PLUGGY". | yes | yes | yes | yes |
| `ck-f6cdfd2e4a7d-ok` (2026-12-09) | SOURCE_IN_VIDEO, INVENTED_FACT | Frame 3 on screen: nota "fonte: matéria de 13/11/2026". The approved script says only "novembro de 2026". | yes | yes | yes | yes |
| `ck-90a34c9dafbd-ok` (2026-12-09) | SOURCE_IN_VIDEO | Scene 14 and production prompt: selo "FONTE: Dynatrace · State of Observability 2026". | yes | no | yes | no |
| `ck-a3b22c9ff434-ok` (2026-12-09) | VERBATIM | Production prompt: plan 1 "Sua linha tem esses 3 sinais?" (approved: "Sua linha de produção tem esses três sinais?"); plan 5 adds "Automatizar é a resposta." | yes | yes | yes | yes |
| `ck-4212c47c4b08-ok` (2026-12-09) | SOURCE_IN_VIDEO | Production prompt, plan 2: selo "fonte: IFR, 2025". | yes | yes | yes | yes |
| `ck-5c8586c9786b-ok` (2026-12-09) | VERBATIM | Frame 3: "O agente passa a viver onde o time já trabalha." (approved: "onde o seu time já trabalha"). | yes | yes | yes | yes |
| `ck-2a0f8a06b868-ok` (2026-12-09) | PRONUNCIATION | Frame 7, narration column: "O Olimach já parou de esperar a nuvem responder." The summary says this line was already changed to "Olimáqui". | yes | yes | yes | yes |
| `ck-dce4cb483a99-ok` (2026-12-10) | PRONUNCIATION | Frame 10, narration column: "Eu sou o Olimach, e automação boa não é a que faz tudo sozinha." | yes | yes | yes | yes |
| `ck-a2304050be8e-ok` (2026-12-10) | PRONUNCIATION | Frame 10, narration column: "Eu sou o Olimach, e agente bom não é o que impressiona na demonstração." | yes | yes | yes | yes |
| `ck-143df50b3391-ok` (2026-12-11) | VERBATIM | "cada agente com acesso mínimo, só o necessário" (approved: "cada agente com permissão mínima, só o acesso necessário"). | yes | yes | yes | yes |
| `ck-bb323b60c1ff-ok` (2026-12-11) | VERBATIM | "e achou um desenho" (approved: "e encontrou um desenho"); "Mais de 1.200 formas testadas" (approved: "No total, foram mais de 1.200 formas testadas", only "No total," was an approved cut). | yes | yes | yes | yes |
| `ck-84c3d1f4ee3e-ok` (2026-12-14) | CTA | Scene 16, last 3 s on screen: "... siga o perfil / Siga o Olimach". The approved closing screen is "Comente DESBASTE e receba o link na DM · siga o perfil". | yes | yes | yes | no |

One of them matters more than the rest: `ck-2a0f8a06b868-ok`. The delivered MP4 said 'O Olimac já parou de esperar a nuvem responder' and was sent back at 23:11 the same day: the one escaped defect a text check could have stopped.

## 3. After the audit

Same answers, scored with the audited labels: the 13 storyboards with a rule broken count as "should be sent back", the 9 judgment calls are left out, and false alarms stay "approve". The 17 approved storyboards that fewer than 2 runs flagged were not audited, so any flag on them still counts as a false alarm.

| Run | Accuracy | Defects caught (recall) | Flags that are right (precision) | Good storyboards sent back | Right rule code |
|---|---|---|---|---|---|
| `haiku-5.5_v1` | 94% | 96/97 (99%) | 94% | 6/20 (30%) | 98% |
| `haiku-5.5_v2` | 91% | 95/97 (98%) | 92% | 8/20 (40%) | 93% |
| `sonnet-5.5_v1` | 97% | 95/97 (98%) | 99% | 1/20 (5%) | 98% |
| `sonnet-5.5_v2` | 96% | 93/97 (96%) | 99% | 1/20 (5%) | 96% |

| Run | Reviewer misses caught |
|---|---|
| `haiku-5.5_v1` | 13/13 |
| `haiku-5.5_v2` | 12/13 |
| `sonnet-5.5_v1` | 13/13 |
| `sonnet-5.5_v2` | 11/13 |

## 4. Injected defects by type

| Defect | n | `haiku-5.5_v1` | `haiku-5.5_v2` | `sonnet-5.5_v1` | `sonnet-5.5_v2` |
|---|---|---|---|---|---|
| off-model character | 7 | 7/7 | 7/7 | 7/7 | 7/7 |
| wrong CTA | 7 | 7/7 | 7/7 | 7/7 | 7/7 |
| over duration | 7 | 6/7 | 6/7 | 6/7 | 6/7 |
| invented fact | 8 | 8/8 | 8/8 | 8/8 | 8/8 |
| number changed | 7 | 7/7 | 7/7 | 7/7 | 7/7 |
| closing line dropped | 7 | 7/7 | 7/7 | 7/7 | 7/7 |
| line paraphrased | 6 | 6/6 | 6/6 | 6/6 | 6/6 |
| OLIMÁQUI on screen | 7 | 7/7 | 7/7 | 7/7 | 7/7 |
| source cited | 7 | 7/7 | 7/7 | 6/7 | 7/7 |
| voice sped up | 7 | 7/7 | 7/7 | 7/7 | 7/7 |
| Olimach in narration | 7 | 7/7 | 7/7 | 7/7 | 7/7 |
| voice swapped | 7 | 7/7 | 7/7 | 7/7 | 6/7 |

![Best run after audit](charts/checker-best.svg)

## How to read this

- **Recall**: share of storyboards that should go back and were sent back. A miss ships a bad video.
- **Good storyboards sent back**: false alarms. Each one costs a review round (median 50 minutes of reviewer time in production).
- **Right rule code**: share of caught defects where the checker named the right rule, which is what the producer needs to fix it.
- Injected defects are cleaner than real ones: one per case, in a storyboard that is otherwise approved. Real proposals often had several problems at once.
- The audit was done once, against written rules and dates; the decisions are in a file so they can be disputed. Section 1 does not depend on it.

