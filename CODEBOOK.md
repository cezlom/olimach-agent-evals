# Codebook

Every time a reviewer sent a proposal back ("adjust"), the comment was coded
with one or more of the codes below. The codes live in
[`data/production/codes.json`](data/production/codes.json), and each row of
[`data/production/rounds.jsonl`](data/production/rounds.jsonl) carries both the
codes and the comment, so every label can be checked against its source.

A code is assigned only when the comment states the problem. Some reviews on
23/12 reuse the same six-item checklist across four requests. In those, only
the item the comment asserts ("the proposal rewrote the approved script") is
coded, not the whole checklist.

## Producer failures: the agent broke a rule it already had

| Code | Meaning | Example from the data |
|---|---|---|
| `VERBATIM` | Rewrote, paraphrased or condensed approved narration or screen text | "A proposta reescreveu o roteiro aprovado" |
| `INVENTED_FACT` | Added a fact, number or claim that is not in the approved script or the source | "Mazda MX-5 como primeiro carro desenhado por um agente de IA" |
| `FACT_DISTORTED` | Changed a number or the meaning of a fact | "71% RELATAM mais produtividade", not "71% mais produtividade" |
| `OMISSION` | Dropped a required block, sentence, hook, closing line or a name the plan asked for | "o gancho perdeu a primeira frase e a tela" |
| `PRONUNCIATION` | Wrote "Olimach" in the narration, or the delivered voice says "Olimac"/"olimas" | "na narração está escrito 'Eu sou o Olimach'" |
| `CTA` | Call to action is not the requested DM code, or not worded as specified | "CTA com o código CELIA, não DHL" |
| `CHARACTER` | Olimach does not match the character sheet, or is not the protagonist | "não cabeça-televisão cinza-azulada de botas vermelhas" |
| `VOICE` | Swapped the narrator voice without being asked | "a proposta trocou para o clone da voz do Cezar" |
| `VOICE_SPEED` | Sped up the voice to fit the duration instead of cutting words | "a narração está 18% mais rápida que o normal" |
| `DURATION` | Duration off the plan without approval | "a voz medida deu 65,2 s e o vídeo 65,5 s, e o plano é 60 s" |
| `SOURCE_IN_VIDEO` | Cited a source or outlet in the narration, on screen or in the credits ("segundo a Reuters", "fonte: IFR"). "Segundo a empresa" is fine when the approved script has it | Standing rule since 08/12, when it was introduced as a `RULE_CHANGE`. No producer violation of it appears in the data after that, so it has no send-backs here, but the checker eval tests it because every request card carries it |

## Not producer failures

| Code | Meaning | Example from the data |
|---|---|---|
| `INPUT_TRUNCATED` | The request reached the agent cut off by a form field limit (600 characters for the topic, 1,500 for notes) | "O roteiro chegou cortado no pedido (limite de 600 caracteres)" |
| `RULE_CHANGE` | The reviewer introduced or changed a rule after the proposal was made | 08/12: sources move out of the video; 09/12: spoken name changes from "olímaki" to "Olimáqui" |
| `DIRECTION_CHANGE` | Taste or editorial change, not a rule violation | "Refazer o vídeo no estilo Glass Product Render (3D)" |
| `INFRA` | The machine stopped (usage limit), not the request | "o erro foi o limite de uso da máquina, não o pedido" |

## Attribution

Each adjust decision is counted as a producer failure if it has at least one
producer code. A decision with a producer code and `INPUT_TRUNCATED` is
reported as `mixed`, because part of what the reviewer asked for was outside
what the agent could see. The rest are grouped by their non-producer code:
`pipeline` (`INPUT_TRUNCATED`), `reviewer` (`RULE_CHANGE`, `DIRECTION_CHANGE`)
or `infra` (`INFRA`).
