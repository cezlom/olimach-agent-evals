#!/usr/bin/env python3
"""Score model outputs against a case file. Standard library only.

Two kinds of cases are supported, and a file may mix them:

  verdict cases  {"id", "expected_verdict": "approve"|"adjust", "expected_codes": [...]}
                 output: {"id", "verdict", "codes"}
  string cases   {"id", "expected_contains": [...], "expected_not_contains": [...]}
                 output: {"id", "output"}   (legacy v1 dataset)

Cases with neither are reported as "manual" and never auto-approved.
A case with no output counts as a failure and is listed, never skipped.
If an outputs file has several records for one id, the last one without an
error wins.

Usage:
  python3 evals/score.py CASES OUTPUTS [--json REPORT.json] [--min-accuracy 0.8]
Exit code 1 if --min-accuracy is set and verdict accuracy is below it, or if
any output id is not in the case file.
"""
import argparse
import collections
import hashlib
import json
import re
import statistics
import sys
import unicodedata


def load(path):
    with open(path, encoding="utf-8") as f:
        return [json.loads(line) for line in f if line.strip()]


def norm(s):
    return re.sub(r"\s+", " ", unicodedata.normalize("NFC", s or "")).strip().casefold()


def case_sha(case):
    """Fingerprint of what the model was shown, so answers to an older version of
    a case are never scored against a newer one."""
    text = f"{case.get('reference', '')}\n---\n{case.get('candidate', '')}"
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:12]


def latest_outputs(rows):
    out = {}
    for r in rows:
        if r.get("error") and r["id"] in out:
            continue
        out[r["id"]] = r
    return out


def check_strings(case, text):
    t = norm(text)
    return (all(norm(s) in t for s in case.get("expected_contains") or [])
            and all(norm(s) not in t for s in case.get("expected_not_contains") or []))


def ratio(a, b):
    return a / b if b else None


def score(cases, outputs):
    outs = latest_outputs(outputs)
    rep = {"cases": len(cases), "missing": [], "stale": [], "unknown_ids": sorted(set(outs) - {c["id"] for c in cases}),
           "manual": 0, "string": {"pass": 0, "fail": [], "total": 0}}
    tp = fp = tn = fn = 0
    parse_errors, code_hits, code_total = [], 0, 0
    by_op = collections.defaultdict(lambda: {"n": 0, "detected": 0, "code_match": 0})
    by_kind = collections.defaultdict(lambda: {"n": 0, "correct": 0})
    false_rejects = []
    lat, cost, toks_in, toks_out = [], 0.0, 0, 0

    for c in cases:
        o = outs.get(c["id"])
        if o and o.get("case_sha") and "candidate" in c and o["case_sha"] != case_sha(c):
            rep["stale"].append(c["id"])
            o = None
        if o is None or o.get("error"):
            rep["missing"].append(c["id"])
        if o:
            if o.get("latency_s") is not None:
                lat.append(o["latency_s"])
            cost += o.get("cost_usd") or 0
            toks_in += o.get("input_tokens") or 0
            toks_out += o.get("output_tokens") or 0

        if "expected_verdict" in c:
            exp = c["expected_verdict"]
            got = (o or {}).get("verdict") if o and not o.get("error") else None
            if o and not o.get("error") and got is None:
                parse_errors.append(c["id"])
            kind = c.get("kind", "case")
            by_kind[kind]["n"] += 1
            by_kind[kind]["correct"] += got == exp
            if exp == "adjust":
                op = c.get("operator") or "adjust"
                by_op[op]["n"] += 1
                if got == "adjust":
                    tp += 1
                    by_op[op]["detected"] += 1
                    want = set(c.get("expected_codes") or [])
                    if want and want <= set(o.get("codes") or []):
                        by_op[op]["code_match"] += 1
                        code_hits += 1
                else:
                    fn += 1
                code_total += bool(c.get("expected_codes"))
            else:
                if got == "adjust":
                    fp += 1
                    false_rejects.append({"id": c["id"], "codes": o.get("codes")})
                elif got == "approve":
                    tn += 1
                else:
                    fp += 1  # no answer on a good proposal is not an approve
                    false_rejects.append({"id": c["id"], "codes": None})
        elif c.get("expected_contains") or c.get("expected_not_contains"):
            rep["string"]["total"] += 1
            text = (o or {}).get("output") or ""
            if o and check_strings(c, text):
                rep["string"]["pass"] += 1
            else:
                rep["string"]["fail"].append(c["id"])
        else:
            rep["manual"] += 1

    n_verdict = tp + fp + tn + fn
    if n_verdict:
        precision, recall = ratio(tp, tp + fp), ratio(tp, tp + fn)
        rep["verdict"] = {
            "n": n_verdict, "accuracy": ratio(tp + tn, n_verdict),
            "adjust_precision": precision, "adjust_recall": recall,
            "adjust_f1": (2 * precision * recall / (precision + recall)) if precision and recall else 0.0,
            "false_reject_rate": ratio(fp, fp + tn), "tp": tp, "fp": fp, "tn": tn, "fn": fn,
            "code_match_rate": ratio(code_hits, code_total), "parse_errors": parse_errors,
            "false_rejects": false_rejects,
            "by_kind": dict(by_kind), "by_operator": dict(sorted(by_op.items())),
        }
    rep["usage"] = {"cost_usd": round(cost, 4), "input_tokens": toks_in, "output_tokens": toks_out,
                    "latency_median_s": round(statistics.median(lat), 2) if lat else None,
                    "latency_p90_s": round(sorted(lat)[int(0.9 * (len(lat) - 1))], 2) if lat else None}
    return rep


def fmt(x, pct=True):
    if x is None:
        return "n/a"
    return f"{100 * x:.1f}%" if pct else f"{x}"


def print_report(rep):
    print(f"cases: {rep['cases']} | missing outputs: {len(rep['missing'])} "
          f"(stale: {len(rep['stale'])}) | manual: {rep['manual']}")
    v = rep.get("verdict")
    if v:
        print(f"verdict accuracy {fmt(v['accuracy'])} | adjust precision {fmt(v['adjust_precision'])} "
              f"recall {fmt(v['adjust_recall'])} F1 {fmt(v['adjust_f1'])} | "
              f"false rejects {v['fp']}/{v['fp'] + v['tn']} ({fmt(v['false_reject_rate'])}) | "
              f"right code {fmt(v['code_match_rate'])} | parse errors {len(v['parse_errors'])}")
        for op, s in v["by_operator"].items():
            print(f"  {op:12} detected {s['detected']}/{s['n']}  right code {s['code_match']}/{s['n']}")
    s = rep["string"]
    if s["total"]:
        print(f"string checks: {s['pass']}/{s['total']} pass")
        for cid in s["fail"]:
            print(f"  FAIL {cid}")
    u = rep["usage"]
    print(f"cost US$ {u['cost_usd']} | tokens in {u['input_tokens']} out {u['output_tokens']} | "
          f"latency median {u['latency_median_s']} s p90 {u['latency_p90_s']} s")
    for cid in rep["missing"]:
        print(f"  MISSING {cid}")
    for cid in rep["unknown_ids"]:
        print(f"  UNKNOWN ID IN OUTPUTS {cid}")


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("cases")
    ap.add_argument("outputs")
    ap.add_argument("--json")
    ap.add_argument("--min-accuracy", type=float)
    a = ap.parse_args(argv)
    rep = score(load(a.cases), load(a.outputs))
    print_report(rep)
    if a.json:
        with open(a.json, "w", encoding="utf-8") as f:
            json.dump(rep, f, ensure_ascii=False, indent=1)
    bad = bool(rep["unknown_ids"])
    if a.min_accuracy is not None and (rep.get("verdict") or {}).get("accuracy", 0) < a.min_accuracy:
        bad = True
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
