#!/usr/bin/env python3
"""Export the approval-panel history into the public, scrubbed dataset.

Reads a local copy of the panel (one folder per request with pedido.json, plus
logs/*.json written by the producer agent runs) and writes:

  data/production/requests.jsonl  one row per request
  data/production/rounds.jsonl    one row per review decision (approve/adjust)
  data/production/runs.jsonl      one row per producer agent run (cost, latency)

Usage:
  python3 tools/export_production.py PANEL_DIR [--exclude-ids FILE]

PANEL_DIR is private and never committed. --exclude-ids lists requests from
other clients (one id per line) so only Olimach work is exported.
"""
import argparse
import glob
import json
import os
import re
import sys
from datetime import datetime

sys.path.insert(0, os.path.dirname(__file__))
from common import ALL_CODES, attribution, scrub, write_jsonl  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "data", "production")
FIELD_LIMITS = {"tema": 600, "observacoes": 1500}
PHASES = {"roteiro e prompt mestre": "script", "storyboard": "storyboard"}
MUSE = re.compile(r"\bmuse\b|vig[ií]lia", re.I)
DELIVERY = re.compile(r"\bentreg|\bMP4\b", re.I)


def ts(s):
    return datetime.fromisoformat(s.replace("Z", "+00:00"))


def phase_of(text):
    text = text.replace("proposta pronta: ", "proposta: ").replace("proposta: ", "")
    return PHASES.get(text, "other")


def export_request(p, codes):
    hist = p.get("historico", [])
    rounds, phase, proposed_at, n_in_phase = [], None, None, {}
    for e in hist:
        state, text = e.get("estado"), e.get("texto", "") or ""
        if state == "aguardando_aprovacao":
            phase, proposed_at = phase_of(text), e["em"]
            continue
        if state not in ("aprovado", "ajustar"):
            continue
        if e.get("por") != "Cezar":  # machine-side "resumed after usage limit" notes
            continue
        key = f"{p['id']}@{e['em'][:16]}"
        decision = "approve" if state == "aprovado" else "adjust"
        n_in_phase[phase] = n_in_phase.get(phase, 0) + 1
        is_default_text = text.startswith(("aprovou roteiro", "aprovou storyboard"))
        row_codes = codes.get(key, []) if decision == "adjust" else []
        unknown = set(row_codes) - ALL_CODES
        if unknown:
            raise SystemExit(f"unknown codes {unknown} in {key}")
        if decision == "adjust" and not row_codes:
            raise SystemExit(f"adjust decision without codes: {key}")
        rounds.append({
            "key": key,
            "request": p["id"],
            "phase": phase,
            "stage": "delivery" if decision == "adjust" and DELIVERY.search(text[:120]) else "proposal",
            "round": n_in_phase[phase],
            "proposed_at": proposed_at,
            "decided_at": e["em"],
            "review_minutes": round((ts(e["em"]) - ts(proposed_at)).total_seconds() / 60, 1) if proposed_at else None,
            "decision": decision,
            "reviewer": "muse" if MUSE.search(text) else "panel_owner",
            "comment": None if is_default_text else scrub(text),
            "codes": row_codes,
            "attribution": attribution(row_codes) if decision == "adjust" else None,
        })
    d = p.get("dados", {})
    request = {
        "request": p["id"],
        "title": scrub(p.get("titulo", "")),
        "created_at": p.get("criado_em"),
        "final_state": p.get("estado"),
        "duration_s": d.get("duracao"),
        "voice": d.get("voz"),
        "style": d.get("estilo"),
        "fields_at_limit": [k for k, lim in FIELD_LIMITS.items() if len(str(d.get(k, ""))) >= lim],
        "decisions": len(rounds),
        "adjusts": sum(r["decision"] == "adjust" for r in rounds),
    }
    return request, rounds


def export_runs(panel_dir, keep_ids):
    runs = []
    for path in sorted(glob.glob(os.path.join(panel_dir, "logs", "*.json"))):
        m = re.match(r"(\d{4}-\d{2}-\d{2})_(\d{4})_([0-9a-f]{12})_(\w+)\.json$", os.path.basename(path))
        if not m or m.group(3) not in keep_ids:
            continue
        try:
            d = json.load(open(path, encoding="utf-8"))
        except ValueError:
            continue
        usage = d.get("usage") or {}
        models = d.get("modelUsage") or {}
        runs.append({
            "request": m.group(3),
            "step": {"proposta": "proposal", "producao": "production"}.get(m.group(4), m.group(4)),
            "started": f"{m.group(1)}T{m.group(2)[:2]}:{m.group(2)[2:]}",
            "models": sorted(models),
            "main_model": max(models, key=lambda k: models[k].get("costUSD", 0)) if models else None,
            "duration_s": round((d.get("duration_ms") or 0) / 1000, 1),
            "api_duration_s": round((d.get("duration_api_ms") or 0) / 1000, 1),
            "turns": d.get("num_turns"),
            "cost_usd": round(d.get("total_cost_usd") or 0, 4),
            "input_tokens": (usage.get("input_tokens") or 0)
            + (usage.get("cache_creation_input_tokens") or 0)
            + (usage.get("cache_read_input_tokens") or 0),
            "output_tokens": usage.get("output_tokens") or 0,
            "error": bool(d.get("is_error")),
        })
    return runs


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("panel_dir")
    ap.add_argument("--exclude-ids")
    a = ap.parse_args()
    exclude = set()
    if a.exclude_ids:
        exclude = {l.strip() for l in open(a.exclude_ids) if l.strip() and not l.startswith("#")}
    codes = json.load(open(os.path.join(OUT, "codes.json"), encoding="utf-8"))
    requests, rounds = [], []
    for path in sorted(glob.glob(os.path.join(a.panel_dir, "*", "pedido.json"))):
        p = json.load(open(path, encoding="utf-8"))
        if p["id"] in exclude or p.get("tipo") != "video":
            continue
        req, rds = export_request(p, codes)
        requests.append(req)
        rounds.extend(rds)
    used = {r["key"] for r in rounds if r["decision"] == "adjust"}
    stale = set(codes) - used - {"_doc"}
    if stale:
        raise SystemExit(f"codes.json has keys with no matching decision: {sorted(stale)}")
    runs = export_runs(a.panel_dir, {r["request"] for r in requests})
    write_jsonl(os.path.join(OUT, "requests.jsonl"), requests)
    write_jsonl(os.path.join(OUT, "rounds.jsonl"), rounds)
    write_jsonl(os.path.join(OUT, "runs.jsonl"), runs)
    print(f"requests {len(requests)} | decisions {len(rounds)} | runs {len(runs)}")


if __name__ == "__main__":
    main()
