#!/usr/bin/env python3
"""Scorer minimo: le dataset.jsonl + outputs.jsonl ({id, output}) e reporta acertos.
Sem dependencias. Uso: python3 score.py dataset.jsonl outputs.jsonl"""
import json, sys, collections

def load(path):
    return [json.loads(l) for l in open(path, encoding="utf-8") if l.strip()]

def main():
    dataset = load(sys.argv[1] if len(sys.argv) > 1 else "dataset.jsonl")
    outputs = {o["id"]: o.get("output", "") for o in load(sys.argv[2] if len(sys.argv) > 2 else "outputs.jsonl")}
    by_cat = collections.Counter(); ok_cat = collections.Counter(); failures = []
    for case in dataset:
        out = outputs.get(case["id"], "")
        by_cat[case["category"]] += 1
        ok = all(s in out for s in case.get("expected_contains", [])) and \
             all(s not in out for s in case.get("expected_not_contains", []))
        # casos sem contains/not_contains sao de revisao manual (julgamento), nao auto-aprovam
        if not case.get("expected_contains") and not case.get("expected_not_contains"):
            ok = None
        if ok:
            ok_cat[case["category"]] += 1
        elif ok is False:
            failures.append((case["id"], case["category"], out[:120]))
    auto = sum(1 for c in dataset if c.get("expected_contains") or c.get("expected_not_contains"))
    print(f"casos: {len(dataset)} | automaticos: {auto} | manuais: {len(dataset)-auto}")
    for cat in sorted(by_cat):
        print(f"{cat}: {ok_cat[cat]} ok / {by_cat[cat]} casos")
    for fid, cat, out in failures:
        print(f"FALHA {fid} [{cat}]: {out!r}")

if __name__ == "__main__":
    main()
