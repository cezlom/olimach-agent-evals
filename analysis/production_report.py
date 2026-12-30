#!/usr/bin/env python3
"""Production replay: how often the producer agent's proposals pass review,
why they are sent back, and what each agent run costs.

Reads data/production/*.jsonl and writes results/production-replay.md plus
SVG charts in results/charts/. Standard library only.
"""
import collections
import os
import statistics
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tools"))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import PRODUCER_CODES, read_jsonl  # noqa: E402
from svg import bar_chart  # noqa: E402

DATA = os.path.join(ROOT, "data", "production")
RES = os.path.join(ROOT, "results")
CHARTS = os.path.join(RES, "charts")


def pct(a, b):
    return f"{100 * a / b:.0f}%" if b else "n/a"


def p90(xs):
    xs = sorted(xs)
    return xs[min(len(xs) - 1, int(round(0.9 * (len(xs) - 1))))] if xs else 0


def first_pass(rounds, phase, ignore_non_producer=False):
    """Share of (request, phase) whose first proposal was approved.

    With ignore_non_producer, an adjust caused only by pipeline/reviewer
    reasons is skipped, so only the agent's own failures count."""
    by_req = collections.defaultdict(list)
    for r in rounds:
        if r["phase"] == phase and r["stage"] == "proposal":
            by_req[r["request"]].append(r)
    ok = total = 0
    for rs in by_req.values():
        rs.sort(key=lambda r: r["decided_at"])
        if ignore_non_producer:
            rs = [r for r in rs if r["decision"] == "approve" or set(r["codes"]) & PRODUCER_CODES]
        if not rs:
            continue
        total += 1
        ok += rs[0]["decision"] == "approve"
    return ok, total


def rounds_to_approval(rounds, phase):
    by_req = collections.defaultdict(int)
    approved = set()
    for r in rounds:
        if r["phase"] == phase and r["stage"] == "proposal":
            by_req[r["request"]] += 1
            if r["decision"] == "approve":
                approved.add(r["request"])
    counts = [n for req, n in by_req.items() if req in approved]
    return counts


def main():
    requests = read_jsonl(os.path.join(DATA, "requests.jsonl"))
    rounds = read_jsonl(os.path.join(DATA, "rounds.jsonl"))
    runs = read_jsonl(os.path.join(DATA, "runs.jsonl"))
    os.makedirs(CHARTS, exist_ok=True)

    adjusts = [r for r in rounds if r["decision"] == "adjust"]
    approves = [r for r in rounds if r["decision"] == "approve"]
    delivered = sum(r["final_state"] == "entregue" for r in requests)
    dates = sorted(r["decided_at"][:10] for r in rounds)

    attr = collections.Counter(r["attribution"] for r in adjusts)
    code_count = collections.Counter(c for r in adjusts for c in r["codes"])
    producer_adj = [r for r in adjusts if set(r["codes"]) & PRODUCER_CODES]
    escaped = [r for r in adjusts if r["stage"] == "delivery"]

    fp = {ph: first_pass(rounds, ph) for ph in ("script", "storyboard")}
    fpp = {ph: first_pass(rounds, ph, ignore_non_producer=True) for ph in ("script", "storyboard")}
    rta = {ph: rounds_to_approval(rounds, ph) for ph in ("script", "storyboard")}

    # weekly view
    def week(d):
        day = int(d[8:10])
        return "08–14/12" if day <= 14 else "15–24/12"
    wk = collections.defaultdict(lambda: collections.Counter())
    for r in rounds:
        if r["stage"] != "proposal":
            continue
        w = week(r["decided_at"])
        wk[w]["decisions"] += 1
        wk[w][r["decision"]] += 1
        if set(r["codes"]) & PRODUCER_CODES:
            wk[w]["producer_fail"] += 1
        if "VERBATIM" in r["codes"]:
            wk[w]["verbatim"] += 1

    # review latency
    lat = collections.defaultdict(list)
    for r in rounds:
        if r["review_minutes"] is not None and r["review_minutes"] >= 0:
            lat[r["reviewer"]].append(r["review_minutes"])

    # runs
    by_step = collections.defaultdict(list)
    for r in runs:
        if not r["error"]:
            by_step[r["step"]].append(r)
    cost_per_req = collections.defaultdict(float)
    for r in runs:
        cost_per_req[r["request"]] += r["cost_usd"]
    delivered_ids = {r["request"] for r in requests if r["final_state"] == "entregue"}
    cpv = [v for k, v in cost_per_req.items() if k in delivered_ids]
    main_models = collections.Counter(r["main_model"] for r in runs if r["main_model"])

    # charts
    producer_rows = [(c, n, "default") for c, n in code_count.most_common() if c in PRODUCER_CODES]
    bar_chart(os.path.join(CHARTS, "producer-failures.svg"),
              f"Why proposals were sent back: producer failures ({len(producer_adj)} decisions)",
              producer_rows)
    attr_rows = [
        ("producer failure", attr["producer"], "default"),
        ("producer failure + truncated input", attr["mixed"], "alt"),
        ("truncated input only (pipeline)", attr["pipeline"], "alt"),
        ("rule or direction change (reviewer)", attr["reviewer"], "muted"),
    ]
    bar_chart(os.path.join(CHARTS, "adjust-attribution.svg"),
              f"Who caused each send-back ({len(adjusts)} adjust decisions)", attr_rows, label_w=270)
    fp_rows = []
    for ph in ("script", "storyboard"):
        a, b = fp[ph]
        c, d = fpp[ph]
        fp_rows.append((f"{ph}: approved first time", round(100 * a / b), "default"))
        fp_rows.append((f"{ph}: no producer failure first time", round(100 * c / d), "ok"))
    bar_chart(os.path.join(CHARTS, "first-pass.svg"), "First-pass approval rate", fp_rows, unit="%", label_w=300)

    L = []
    L.append("# Production replay: Olimach video agent, December 2026\n")
    L.append(f"Every review decision on the approval panel between {dates[0]} and {dates[-1]}: "
             f"{len(requests)} Olimach video requests ({delivered} delivered), "
             f"{len(rounds)} decisions ({len(approves)} approve, {len(adjusts)} adjust) and "
             f"{len(runs)} logged producer agent runs. Nothing here is simulated: each row is a real "
             "proposal and the decision it got. Reproduce with `python3 analysis/production_report.py`.\n")
    L.append("## Setup\n")
    L.append("- **Producer agent:** headless coding-agent sessions that write the script and prompt, then the "
             "storyboard, then render the video. Model per run is in `runs.jsonl` "
             f"(most expensive model per run: {', '.join(f'{m} ×{n}' for m, n in main_models.most_common())}).")
    L.append("- **Reviewer:** the panel owner. Since 09/12 some reviews are done by Muse, an AI assistant the "
             f"owner delegated review to; {sum(r['reviewer'] == 'muse' for r in rounds)} decisions say "
             "so explicitly and are tagged `muse`. The rest are tagged `panel_owner`.")
    L.append("- **Gate:** nothing is produced without an approve. Two gated phases: script (narration, screen "
             "text, prompt) and storyboard (frames + voice preview). A 'delivery' adjust is a defect found in "
             "the finished MP4.\n")
    L.append("## Results\n")
    L.append("![First-pass approval](charts/first-pass.svg)\n")
    L.append("| Phase | Approved first time | No producer failure first time | Rounds to approval (median / max) |")
    L.append("|---|---|---|---|")
    for ph in ("script", "storyboard"):
        a, b = fp[ph]
        c, d = fpp[ph]
        xs = rta[ph]
        L.append(f"| {ph} | {a}/{b} ({pct(a, b)}) | {c}/{d} ({pct(c, d)}) | "
                 f"{statistics.median(xs):g} / {max(xs)} |")
    L.append("")
    L.append("\"No producer failure first time\" ignores send-backs caused only by a truncated request or by "
             "a rule the reviewer changed after the proposal was made.\n")
    L.append("![Attribution](charts/adjust-attribution.svg)\n")
    L.append(f"Of {len(adjusts)} send-backs, {attr['producer'] + attr['mixed']} ({pct(attr['producer'] + attr['mixed'], len(adjusts))}) "
             f"include a producer failure. {attr['pipeline'] + attr['mixed']} were affected by the request form "
             f"cutting the brief at 600/1,500 characters, and {attr['reviewer']} came from the reviewer changing a "
             "rule (source out of the video on 08/12, spoken name on 09/12) or the creative direction.\n")
    L.append("![Producer failures](charts/producer-failures.svg)\n")
    L.append("| Code | Send-backs | Share of producer failures |")
    L.append("|---|---|---|")
    for c, n, _ in producer_rows:
        L.append(f"| `{c}` | {n} | {pct(n, len(producer_adj))} |")
    L.append("")
    L.append(f"**Escaped defects:** {len(escaped)} send-backs happened after delivery, all "
             f"{'`PRONUNCIATION`' if all('PRONUNCIATION' in r['codes'] for r in escaped) else 'mixed'}: the "
             "text-to-speech voice said \"Olimac\". In at least one of them (`2a0f8a06b868`) the approved storyboard "
             "still had \"Olimach\" written in the narration, which a text check catches (see "
             "`results/checker-eval.md`). In another (`dc36f8f1733a`) the text was right and the voice still got it "
             "wrong, which only listening to the audio catches.\n")
    L.append("### Over time\n")
    L.append("| Period | Proposal decisions | Approved | Producer failure | `VERBATIM` |")
    L.append("|---|---|---|---|---|")
    for w in ("08–14/12", "15–24/12"):
        c = wk[w]
        L.append(f"| {w} | {c['decisions']} | {c['approve']} ({pct(c['approve'], c['decisions'])}) | "
                 f"{c['producer_fail']} | {c['verbatim']} |")
    L.append("")
    L.append("### Cost and latency of the producer agent\n")
    L.append("Reported by the agent CLI for each run (list-price cost).\n")
    L.append("| Step | Runs | Median time | p90 time | Median cost | p90 cost | Total cost |")
    L.append("|---|---|---|---|---|---|---|")
    for step in ("proposal", "production"):
        rs = by_step.get(step, [])
        if not rs:
            continue
        t = [r["duration_s"] / 60 for r in rs]
        c = [r["cost_usd"] for r in rs]
        L.append(f"| {step} | {len(rs)} | {statistics.median(t):.1f} min | {p90(t):.1f} min | "
                 f"US$ {statistics.median(c):.2f} | US$ {p90(c):.2f} | US$ {sum(c):.2f} |")
    L.append("")
    L.append(f"Cost per delivered video (all runs for the request): median US$ {statistics.median(cpv):.2f}, "
             f"p90 US$ {p90(cpv):.2f}, over {len(cpv)} delivered requests with logs.\n")
    L.append("### Review latency\n")
    L.append("Minutes from proposal to decision.\n")
    L.append("| Reviewer | Decisions | Median | p90 |")
    L.append("|---|---|---|---|")
    for who in ("panel_owner", "muse"):
        xs = lat.get(who, [])
        if xs:
            L.append(f"| {who} | {len(xs)} | {statistics.median(xs):.0f} | {p90(xs):.0f} |")
    L.append("")
    L.append("## What this says\n")
    top = producer_rows[0][0] if producer_rows else "-"
    L.append(f"1. The producer's main failure is `{top}`: rewriting an approved script instead of copying it. "
             "It shows up with invented facts (`INVENTED_FACT`) in the worst cases, so the two should be checked "
             "together.")
    no_prod = len(adjusts) - attr["producer"] - attr["mixed"]
    L.append(f"2. {no_prod} of {len(adjusts)} send-backs ({pct(no_prod, len(adjusts))}) had no producer failure at all, "
             f"and {attr['pipeline'] + attr['mixed']} were at least partly caused by the request form truncating the "
             "brief. Raising the field limits (or attaching the approved script as a file) removes those rounds "
             "without touching the agent.")
    L.append("3. Pronunciation is the only defect that reached delivered videos. Part of it is text (a misspelled "
             "narration line the reviewer approved) and part is audio (right spelling, wrong voice). Closing it takes "
             "both: a text check before approval and an audio check after render (transcribe the voice track and "
             "compare).")
    L.append("4. Nearly every check the reviewer makes is mechanical (word-by-word narration, screen text, "
             "CTA code, spoken vs written name, voice and speed). That is what the checker eval in "
             "`results/checker-*.md` measures: can a model do this review?\n")
    L.append("## Limitations\n")
    L.append("- One brand, one producer setup, three weeks. Rates will move with more data.")
    L.append("- The codes were assigned from the reviewer's comment text using `CODEBOOK.md`; each row keeps "
             "the comment so the coding can be audited or redone.")
    L.append("- The panel keeps only the latest version of each proposal, so the rejected texts themselves "
             "are not available, only the reviewer's description of what was wrong.")
    L.append("- Cost is the list price reported by the CLI, not an invoice.")
    with open(os.path.join(RES, "production-replay.md"), "w", encoding="utf-8") as f:
        f.write("\n".join(L) + "\n")
    print("\n".join(L))


if __name__ == "__main__":
    main()
