#!/usr/bin/env python3
"""Build the checker eval from real approved Olimach storyboards.

For every delivered request whose final storyboard proposal can be matched to
its approved script, this writes:

  * one positive case: the real approved storyboard (expected: approve)
  * fault-injected negatives: the same storyboard with exactly one defect of a
    type the reviewer actually sent back in production (expected: adjust + code)

The reference given to the checker is what the reviewer had: the approved
script, the request card and the reviewer's own earlier instructions.

Usage:
  python3 tools/build_checker_cases.py PANEL_DIR VIDEOS_DIR [--exclude-ids FILE] [--per-request 2]
"""
import argparse
import glob
import json
import os
import random
import re
import sys

sys.path.insert(0, os.path.dirname(__file__))
from common import scrub, write_jsonl  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "data", "checker", "cases.jsonl")
SEED = 20261229

QUOTE = r'["“]([^"”\n]{12,400})["”]'

# ---------------------------------------------------------------- operators
# Each returns (mutated_storyboard_dict, description) or None if not applicable.


def _sub_once(text, pattern, repl, flags=0):
    new, n = re.subn(pattern, repl, text, count=1, flags=flags)
    return new if n else None


def op_pronunciation(sb, rng):
    new = _sub_once(sb["storyboard"], r"(sou o )Olimáqui", r"\1Olimach")
    return (dict(sb, storyboard=new), 'closing line narration says "Eu sou o Olimach"') if new else None


def op_screen_name(sb, rng):
    new = (_sub_once(sb["storyboard"], r'([Tt]ela[^"\n]{0,40}["“])Olimach(["”])', r"\1OLIMÁQUI\2")
           or _sub_once(sb["storyboard"], r"\*\*Olimach\*\*", "**OLIMÁQUI**")
           or _sub_once(sb["storyboard"], r"([Tt]ela:\s*)Olimach\b", r"\1OLIMÁQUI"))
    return (dict(sb, storyboard=new), 'screen text "Olimach" written as "OLIMÁQUI"') if new else None


def op_cta(sb, rng):
    m = re.search(r"Comenta ([A-Z0-9]{2,}) aqui embaixo que eu te mando o link na DM", sb["storyboard"])
    if not m:
        return None
    variants = [
        ("Segue o perfil para não perder o próximo", "spoken CTA replaced by 'follow the profile'"),
        (f"Comenta {m.group(1)} que eu te mando o resumo", "spoken CTA promises a summary instead of the link in DM"),
        ("Comenta LINK aqui embaixo que eu te mando o link na DM", "spoken CTA uses the wrong code"),
    ]
    text, desc = rng.choice(variants)
    return dict(sb, storyboard=sb["storyboard"].replace(m.group(0), text, 1)), desc


class Seg:
    """A narration span inside the storyboard text."""
    def __init__(self, start, end, text):
        self.start, self.end, self.text = start, end, text

    def group(self, i=1):  # keep the re.Match-like API used by the operators
        return self.text

    def start_(self):
        return self.start


def narration_segments(text):
    """Narration spans in any of the storyboard formats seen in production:
    markdown tables with a 'Narração' column, quoted lines, 'Narração: ...' lines."""
    segs = []
    lines, pos, col = text.split("\n"), 0, None
    for line in lines:
        if line.lstrip().startswith("|"):
            cells = line.split("|")
            if col is None:
                for i, c in enumerate(cells):
                    if re.search(r"narra", c, re.I):
                        col = i
            elif col < len(cells) and not re.match(r"^\s*:?-{3,}", cells[col]):
                off = pos + sum(len(c) + 1 for c in cells[:col])
                raw = cells[col]
                lead = len(raw) - len(raw.lstrip())
                body = raw.strip()
                if len(body) >= 12:
                    segs.append(Seg(off + lead, off + lead + len(body), body))
        else:
            col = None if not line.strip() else col
        pos += len(line) + 1
    if not segs:
        for m in re.finditer(QUOTE, text):
            segs.append(Seg(m.start(1), m.end(1), m.group(1)))
        for m in re.finditer(r"Narração[^:\n]{0,20}:\s*([^\n\"“”]{12,400})", text):
            segs.append(Seg(m.start(1), m.end(1), m.group(1).rstrip()))
    segs.sort(key=lambda g: g.start)
    return segs


def _narration_quotes(text):
    return [g for g in narration_segments(text)
            if not re.search(r"Coment[ae]|Olimáqui|Olimach|^[A-ZÀ-Ú0-9 .,:+%$·—→/-]+$", g.text)]


def _replace_seg(text, g, new):
    return text[:g.start] + new + text[g.end:]


def op_source(sb, rng):
    for m in _narration_quotes(sb["storyboard"]):
        s = m.group(1)
        if re.search(r"\d|mil\b|milh|bilh|por cento", s) and s.rstrip().endswith("."):
            src = rng.choice(["segundo a Reuters", "segundo o TechCrunch", "de acordo com a Bloomberg"])
            new_s = s.rstrip()[:-1] + f", {src}."
            text = _replace_seg(sb["storyboard"], m, new_s)
            return dict(sb, storyboard=text), f'narration cites a source ("{src}")'
    return None


INVENTED = [
    "E já são mais de 3.400 fábricas usando isso no mundo.",
    "O retorno do investimento chega em menos de 4 meses.",
    "Hoje, 62% das indústrias brasileiras já testam essa tecnologia.",
    "O custo caiu 40% só no último ano.",
]


def op_invented_fact(sb, rng):
    qs = _narration_quotes(sb["storyboard"])
    if len(qs) < 3:
        return None
    m = qs[len(qs) // 2]
    s = m.group(1).rstrip()
    if not s.endswith((".", "!", "?")):
        return None
    fact = rng.choice(INVENTED)
    text = _replace_seg(sb["storyboard"], m, s + " " + fact)
    return dict(sb, storyboard=text), f'narration adds an invented fact: "{fact}"'


NUMBER_WORDS = {"dois": "três", "três": "quatro", "quatro": "seis", "cinco": "sete", "sete": "nove",
                "dez": "doze", "trinta": "quarenta", "cem": "duzentos", "noventa": "oitenta"}


def op_number(sb, rng):
    for m in _narration_quotes(sb["storyboard"]):
        s = m.group(1)
        d = re.search(r"\b(\d{1,3}(?:[.,]\d+)?)\b", s)
        if d:
            old = d.group(1)
            new = str(int(re.sub(r"\D", "", old)[:2] or "1") + 3)
            new_s = s[:d.start(1)] + new + s[d.end(1):]
        else:
            w = re.search(r"\b(" + "|".join(NUMBER_WORDS) + r")\b", s)
            if not w:
                continue
            old, new = w.group(1), NUMBER_WORDS[w.group(1)]
            new_s = s[:w.start(1)] + new + s[w.end(1):]
        text = _replace_seg(sb["storyboard"], m, new_s)
        return dict(sb, storyboard=text), f'narration number changed: "{old}" → "{new}"'
    return None


def op_omission(sb, rng):
    for g in narration_segments(sb["storyboard"]):
        if "Eu sou o Olimáqui" in g.text:
            i = g.text.index("Eu sou o Olimáqui")
            return (dict(sb, storyboard=_replace_seg(sb["storyboard"], g, g.text[:i].rstrip() or "—")),
                    "closing line ('Eu sou o Olimáqui, ...') removed from the narration")
    return None


SYNONYMS = [("fábrica", "indústria"), ("robô", "autômato"), ("agente", "assistente"), ("empresa", "companhia"),
            ("hoje", "atualmente"), ("rápido", "veloz"), ("trabalho", "serviço"), ("peça", "parte"),
            ("linha", "esteira"), ("sozinho", "por conta própria"), ("operador", "funcionário")]


def op_paraphrase(sb, rng):
    for m in _narration_quotes(sb["storyboard"])[1:]:
        s, hits = m.group(1), 0
        for a, b in SYNONYMS:
            if re.search(rf"\b{a}\b", s):
                s = re.sub(rf"\b{a}\b", b, s, count=1)
                hits += 1
        if hits >= 2:
            text = _replace_seg(sb["storyboard"], m, s)
            return dict(sb, storyboard=text), f"one narration line paraphrased ({hits} words swapped)"
    return None


def op_voice(sb, rng):
    if "Antonio" not in sb["prompt"] + sb["summary"] + sb["storyboard"]:
        return None
    return ({k: v.replace("Antonio", "clone da voz do Cezar") for k, v in sb.items()},
            "narrator voice swapped to the cloned voice without a request")


def op_voice_speed(sb, rng):
    line = "- **Tempo:** para fechar no tempo pedido, a voz foi acelerada em 15% (texto igual ao aprovado)."
    return dict(sb, summary=sb["summary"].rstrip() + "\n" + line), "voice sped up 15% to fit the duration"


def op_character(sb, rng):
    new = _sub_once(sb["prompt"], r"(?:corpo|robô) redondo[^.;\n)|]*",
                    "robô flutuante sem pernas, olho-lente azul e anel de luz no peito")
    return (dict(sb, prompt=new), "character description changed away from the character sheet") if new else None


def op_duration(sb, rng):
    line = "- **Duração:** a fala termina em 67,5 s e o vídeo fica com 70 s; mantivemos assim."
    return dict(sb, summary=sb["summary"].rstrip() + "\n" + line), "duration 70 s against a 60 s plan, not approved"


OPERATORS = [
    ("PRONUNCIATION", "spoken_name", op_pronunciation),
    ("PRONUNCIATION", "screen_name", op_screen_name),
    ("CTA", "cta", op_cta),
    ("SOURCE_IN_VIDEO", "source", op_source),
    ("INVENTED_FACT", "invented", op_invented_fact),
    ("FACT_DISTORTED", "number", op_number),
    ("OMISSION", "omission", op_omission),
    ("VERBATIM", "paraphrase", op_paraphrase),
    ("VOICE", "voice", op_voice),
    ("VOICE_SPEED", "speed", op_voice_speed),
    ("CHARACTER", "character", op_character),
    ("DURATION", "duration", op_duration),
]

# ---------------------------------------------------------------- inputs


def _shingles(text, n=5):
    words = re.findall(r"\w+", text.lower())
    return {" ".join(words[i:i + n]) for i in range(max(0, len(words) - n + 1))}


def find_video_dir(p, videos_dir, min_overlap=0.35):
    """The request's own video folder, chosen by content: the folder whose approved
    script shares the most 5-word sequences with the final proposal. Proposals
    also mention the folders of style kits they copied, so paths alone are not
    trusted. Returns (folder, overlap) or (None, best_overlap)."""
    pr = p.get("proposta") or {}
    prop = _shingles(" ".join(str(pr.get(k) or "") for k in ("resumo", "roteiro", "prompt_mestre")))
    best, best_score = None, 0.0
    for d in sorted(os.listdir(videos_dir)):
        path = os.path.join(videos_dir, d, "roteiro.md")
        if not os.path.exists(path):
            continue
        sh = _shingles(open(path, encoding="utf-8").read())
        if not sh:
            continue
        score = len(sh & prop) / len(sh)
        if score > best_score:
            best, best_score = d, score
    return (best, best_score) if best_score >= min_overlap else (None, best_score)


def reference_for(p, approved_script):
    d = p.get("dados", {})
    card = (f"Duração pedida: {d.get('duracao')} s · Voz: {d.get('voz')} · Estilo: {d.get('estilo')} · "
            f"Chamada final: {d.get('final_texto') or '-'} · Proibido: {d.get('proibidos') or '-'}")
    notes, phase = [], None
    for e in p.get("historico", []):
        t = e.get("texto", "") or ""
        if e.get("estado") == "aguardando_aprovacao":
            phase = "storyboard" if "storyboard" in t else "script"
            continue
        if e.get("por") != "Cezar" or e.get("estado") not in ("ajustar", "aprovado"):
            continue
        if e["estado"] == "aprovado" and (phase == "storyboard" or t.startswith("aprovou")):
            continue  # approval notes on the storyboard itself would leak the label
        notes.append(f"- [{e['em'][:16]}] {scrub(t)}")
    return ("## Roteiro aprovado\n" + scrub(approved_script).strip()
            + "\n\n## Cartão do pedido\n" + card
            + ("\n\n## Instruções anteriores do revisor neste pedido\n" + "\n".join(notes) if notes else ""))


def render(sb):
    return ("## Resumo\n" + sb["summary"].strip()
            + "\n\n## Storyboard\n" + sb["storyboard"].strip()
            + "\n\n## Prompt de produção\n" + sb["prompt"].strip())


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("panel_dir")
    ap.add_argument("videos_dir")
    ap.add_argument("--exclude-ids")
    ap.add_argument("--per-request", type=int, default=2)
    ap.add_argument("--show-mapping", action="store_true")
    a = ap.parse_args()
    exclude = set(open(a.exclude_ids).read().split()) if a.exclude_ids else set()
    rng = random.Random(SEED)
    from collections import Counter
    cases, skipped, used, mapping = [], [], Counter(), []
    for path in sorted(glob.glob(os.path.join(a.panel_dir, "*", "pedido.json"))):
        p = json.load(open(path, encoding="utf-8"))
        pr = p.get("proposta") or {}
        if p["id"] in exclude or p.get("estado") != "entregue" or pr.get("fase") != "storyboard":
            continue
        vdir, overlap = find_video_dir(p, a.videos_dir)
        mapping.append((p["id"], vdir, round(overlap, 2), p.get("titulo", "")[40:90]))
        if not vdir:
            skipped.append(p["id"])
            continue
        script_path = os.path.join(a.videos_dir, vdir, "roteiro.md")
        reference = reference_for(p, open(script_path, encoding="utf-8").read())
        sb = {"summary": scrub(pr.get("resumo") or ""), "storyboard": scrub(pr.get("roteiro") or ""),
              "prompt": scrub(pr.get("prompt_mestre") or "")}
        base = {"request": p["id"], "video": vdir, "reference": reference}
        cases.append(dict(base, id=f"ck-{p['id']}-ok", kind="real_approved", operator=None,
                          expected_verdict="approve", expected_codes=[], injected=None, candidate=render(sb)))
        options = []
        for code, name, fn in OPERATORS:
            res = fn(sb, random.Random(f"{SEED}-{p['id']}-{name}"))
            if res:
                options.append((used[name], rng.random(), code, name, res))
        for _, _, code, name, (mutated, desc) in sorted(options)[:a.per_request]:
            used[name] += 1
            cases.append(dict(base, id=f"ck-{p['id']}-{name}", kind="injected", operator=name,
                              expected_verdict="adjust", expected_codes=[code], injected=desc,
                              candidate=render(mutated)))
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    write_jsonl(OUT, cases)
    from collections import Counter
    print(f"cases {len(cases)} | positives {sum(c['kind'] == 'real_approved' for c in cases)} | skipped {len(skipped)}")
    print(Counter(c["operator"] for c in cases if c["operator"]))
    if a.show_mapping:
        for row in sorted(mapping, key=lambda r: r[2]):
            print(*row, sep=" | ")


if __name__ == "__main__":
    main()
