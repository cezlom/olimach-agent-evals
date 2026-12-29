#!/usr/bin/env python3
"""Compare checker runs (model x prompt) and write results/checker-eval.md.

Reads data/checker/cases.jsonl and every results/checker/<model>_<prompt>.jsonl.
Standard library only.
"""
import glob
import json
import os
import re
import sys
import unicodedata

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "evals"))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import score  # noqa: E402
from svg import bar_chart  # noqa: E402

CASES = os.path.join(ROOT, "data", "checker", "cases.jsonl")
RUNS = os.path.join(ROOT, "results", "checker")
OUT = os.path.join(ROOT, "results", "checker-eval.md")
CHARTS = os.path.join(ROOT, "results", "charts")

OP_LABEL = {
    "spoken_name": "Olimach in narration", "screen_name": "OLIMÁQUI on screen", "cta": "wrong CTA",
    "source": "source cited", "invented": "invented fact", "number": "number changed",
    "omission": "closing line dropped", "paraphrase": "line paraphrased", "voice": "voice swapped",
    "speed": "voice sped up", "character": "off-model character", "duration": "over duration",
}


QUOTE = re.compile(r'"([^"]{1,400})"|“([^”]{1,400})”|‘([^’]{1,400})’|(?<!\w)\'([^\']{1,400})\'(?!\w)')


def _flat(t):
    t = unicodedata.normalize("NFC", t or "").replace("**", "").replace("*", "")
    return re.sub(r"\s+", " ", t).strip().casefold()


def _reasons(raw):
    try:
        obj = json.loads(raw[raw.index("{"):raw.rindex("}") + 1])
        return [r for r in obj.get("reasons") or [] if isinstance(r, str)]
    except (ValueError, AttributeError):
        return [raw]


def grounding(cases, rows):
    """Share of quoted spans in the checker's reasons that appear verbatim in the
    proposal or the reference. A low share means the checker cites text that is
    not there. Quotes may be trimmed with "..." or split with "/"."""
    by_id = {c["id"]: c for c in cases}
    found = total = 0
    for o in score.latest_outputs(rows).values():
        c = by_id.get(o["id"])
        if not c or o.get("verdict") != "adjust" or not o.get("output"):
            continue
        hay = _flat(c["candidate"]) + " \n " + _flat(c["reference"])
        for reason in _reasons(o["output"]):
            reason = reason.replace('\\"', '"')  # some answers escape quotes twice
            for groups in QUOTE.findall(reason):
                q = next(g for g in groups if g)
                if len(q) < 12:
                    continue
                parts = [x.strip(" .,;:") for x in re.split(r"\.\.\.|…|/", _flat(q))]
                parts = [x for x in parts if len(x) >= 8]
                if not parts:
                    continue
                total += 1
                found += all(x in hay for x in parts)
    return found, total


def p(x):
    return "n/a" if x is None else f"{100 * x:.0f}%"


AUDIT = os.path.join(ROOT, "data", "checker", "audit.json")
MISSED = "missed_by_reviewer"


def audited(cases, audit):
    """Relabel audited approved storyboards: a rule broken (or a rule the checker
    was given that started later) becomes an expected adjust; judgment calls are
    dropped; false alarms stay approve."""
    out = []
    for c in cases:
        a = audit.get(c["id"])
        if not a or a["finding"] == "false_alarm":
            out.append(c)
        elif a["finding"] in ("rule_broken", "rule_not_in_force"):
            out.append(dict(c, expected_verdict="adjust", expected_codes=a["codes"], operator=MISSED,
                            kind="approved_but_broken"))
    return out


def table(L, runs, n_cases, ground=None):
    head = "| Run | Accuracy | Defects caught (recall) | Flags that are right (precision) | Good storyboards sent back | Right rule code |"
    sep = "|---|---|---|---|---|---|"
    if ground:
        head += " Quoted evidence found in the text | Cost / 100 reviews | Median latency |"
        sep += "---|---|---|"
    L += [head, sep]
    for name, r in runs.items():
        v, u = r["verdict"], r["usage"]
        row = (f"| `{name}` | {p(v['accuracy'])} | {v['tp']}/{v['tp'] + v['fn']} ({p(v['adjust_recall'])}) | "
               f"{p(v['adjust_precision'])} | {v['fp']}/{v['fp'] + v['tn']} ({p(v['false_reject_rate'])}) | "
               f"{p(v['code_match_rate'])} |")
        if ground:
            answered = n_cases - len(r["missing"])
            g = ground[name]
            row += (f" {p(g[0] / g[1]) if g[1] else 'n/a'} | US$ {100 * u['cost_usd'] / max(answered, 1):.2f} | "
                    f"{u['latency_median_s']} s |")
        L.append(row)
    L.append("")


def main():
    cases = score.load(CASES)
    with open(AUDIT, encoding="utf-8") as f:
        audit = {k: v for k, v in json.load(f).items() if not k.startswith("_")}
    acases = audited(cases, audit)
    runs, aruns, ground, outs = {}, {}, {}, {}
    for path in sorted(glob.glob(os.path.join(RUNS, "*.jsonl"))):
        name = os.path.basename(path)[:-6]
        rows = score.load(path)
        outs[name] = score.latest_outputs(rows)
        runs[name] = score.score(cases, rows)
        aruns[name] = score.score(acases, rows)
        ground[name] = grounding(cases, rows)
        with open(os.path.join(RUNS, name + ".report.json"), "w", encoding="utf-8") as f:
            json.dump({"against_reviewer": runs[name], "after_audit": aruns[name]}, f, ensure_ascii=False, indent=1)
    if not runs:
        sys.exit("no runs in results/checker/")
    n_pos = sum(c["kind"] == "real_approved" for c in cases)
    n_neg = len(cases) - n_pos
    found = {k: sum(1 for a in audit.values() if a["finding"] == k)
             for k in ("rule_broken", "rule_not_in_force", "judgment_call", "false_alarm")}

    L = ["# Checker eval: can a model do the storyboard review?\n"]
    L.append(f"{len(cases)} cases: {n_pos} real storyboards that the reviewer approved in production, and {n_neg} "
             "copies of them with exactly one injected defect, each of a kind the reviewer actually sent back "
             "(see `results/production-replay.md`). The checker gets what the reviewer had (approved script, "
             "request card, the reviewer's earlier instructions in that request) plus the proposal, and answers "
             "approve or adjust with rule codes. Two models, two prompt versions (`evals/prompts/`), CLI default "
             "sampling, one answer per case. Built by `tools/build_checker_cases.py`, scored by "
             "`evals/score.py`, this page by `analysis/checker_report.py`.\n")

    L.append("## 1. Against the reviewer's decisions\n")
    L.append("Every injected copy is expected to be sent back, every real approved storyboard to be approved.\n")
    table(L, runs, len(cases), ground)
    L.append("Cost is the list price the CLI reports per call. Latency includes CLI start-up. \"Quoted evidence "
             "found\" is the share of quoted excerpts in the checker's reasons that appear verbatim in the "
             "proposal or the reference; it catches made-up justifications. Most of the few misses are quotes with a "
             "word changed or dropped.\n")
    L.append("Every run catches almost every injected defect, but sends back a large share of the storyboards "
             "the reviewer approved. The next section looks at what those storyboards actually contain.\n")

    L.append("## 2. Audit of the approved storyboards the checker sent back\n")
    flagged = sorted({i for i in audit})
    L.append(f"All {len(flagged)} approved storyboards that at least 2 of the 4 runs sent back were checked against "
             "their reference and against the date each rule started in production. Decisions, quotes and dates: "
             "`data/checker/audit.json`.\n")
    L.append("| Finding | Storyboards | Meaning |")
    L.append("|---|---|---|")
    L.append(f"| Rule broken, approved anyway | {found['rule_broken']} | The proposal breaks a rule that was already "
             "in force; the reviewer missed it |")
    L.append(f"| Rule not yet in force | {found['rule_not_in_force']} | Breaks a rule the checker was given, but the "
             "rule started after the approval |")
    L.append(f"| Judgment call | {found['judgment_call']} | The rules do not settle it (the proposal asked the "
             "reviewer in the same document, or the gap is within an unstated tolerance) |")
    L.append(f"| False alarm | {found['false_alarm']} | The checker is wrong |")
    L.append("")
    L.append("The storyboards with a rule broken, and which runs caught each:\n")
    L.append("| Storyboard | Rule | What is in the approved proposal | " + " | ".join(f"`{n}`" for n in runs) + " |")
    L.append("|---|---|---|" + "---|" * len(runs))
    for cid, a in sorted(audit.items(), key=lambda kv: kv[1]["approved"]):
        if a["finding"] != "rule_broken":
            continue
        marks = " | ".join("yes" if outs[n].get(cid, {}).get("verdict") == "adjust" else "no" for n in runs)
        ev = a["evidence"].replace("|", "/")
        L.append(f"| `{cid}` ({a['approved'][:10]}) | {', '.join(a['codes'])} | {ev} | {marks} |")
    L.append("")
    note = audit.get("ck-2a0f8a06b868-ok", {}).get("note")
    if note:
        L.append(f"One of them matters more than the rest: `ck-2a0f8a06b868-ok`. {note}\n")

    L.append("## 3. After the audit\n")
    L.append(f"Same answers, scored with the audited labels: the {found['rule_broken'] + found['rule_not_in_force']} "
             f"storyboards with a rule broken count as \"should be sent back\", the {found['judgment_call']} judgment "
             f"calls are left out, and false alarms stay \"approve\". The "
             f"{n_pos - len(flagged)} approved storyboards that fewer than 2 runs flagged were not audited, so any "
             "flag on them still counts as a false alarm.\n")
    table(L, aruns, len(acases))
    L.append("| Run | Reviewer misses caught |")
    L.append("|---|---|")
    for name, r in aruns.items():
        s = r["verdict"]["by_operator"].get(MISSED, {"detected": 0, "n": 0})
        L.append(f"| `{name}` | {s['detected']}/{s['n']} |")
    L.append("")

    ops = sorted(op for op in {op for r in runs.values() for op in r["verdict"]["by_operator"]})
    L.append("## 4. Injected defects by type\n")
    L.append("| Defect | n | " + " | ".join(f"`{n}`" for n in runs) + " |")
    L.append("|---|---|" + "---|" * len(runs))
    for op in ops:
        nn = next(r["verdict"]["by_operator"][op]["n"] for r in runs.values() if op in r["verdict"]["by_operator"])
        cells = []
        for r in runs.values():
            s = r["verdict"]["by_operator"].get(op)
            cells.append(f"{s['detected']}/{s['n']}" if s else "-")
        L.append(f"| {OP_LABEL.get(op, op)} | {nn} | " + " | ".join(cells) + " |")
    L.append("")

    best = max(aruns, key=lambda k: (aruns[k]["verdict"]["accuracy"] or 0))
    bv = aruns[best]["verdict"]
    rows = [(OP_LABEL.get(op, op), round(100 * s["detected"] / s["n"]), "default")
            for op, s in bv["by_operator"].items() if op != MISSED]
    m = bv["by_operator"].get(MISSED)
    if m:
        rows.append(("rules the reviewer missed", round(100 * m["detected"] / m["n"]), "alt"))
    rows.append(("good storyboards approved", round(100 * bv["tn"] / max(bv["tn"] + bv["fp"], 1)), "ok"))
    bar_chart(os.path.join(CHARTS, "checker-best.svg"), f"Best run after audit ({best}): share caught / approved",
              rows, unit="%", label_w=230)
    L.append("![Best run after audit](charts/checker-best.svg)\n")

    L.append("## How to read this\n")
    L.append("- **Recall**: share of storyboards that should go back and were sent back. A miss ships a bad video.")
    L.append("- **Good storyboards sent back**: false alarms. Each one costs a review round (median 50 minutes of "
             "reviewer time in production).")
    L.append("- **Right rule code**: share of caught defects where the checker named the right rule, which is what "
             "the producer needs to fix it.")
    L.append("- Injected defects are cleaner than real ones: one per case, in a storyboard that is otherwise "
             "approved. Real proposals often had several problems at once.")
    L.append("- The audit was done once, against written rules and dates; the decisions are in a file so they can "
             "be disputed. Section 1 does not depend on it.\n")
    with open(OUT, "w", encoding="utf-8") as f:
        f.write("\n".join(L) + "\n")
    print("\n".join(L))


if __name__ == "__main__":
    main()
