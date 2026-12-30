#!/usr/bin/env python3
"""Run a checker model over the checker cases and record its answers.

Two backends:
  openai      any OpenAI-compatible chat endpoint (OpenRouter by default)
  claude-cli  the `claude` CLI in print mode, with no tools, no MCP servers, no
              settings, no CLAUDE.md and no session persistence: one clean call
              per case, cost and latency as reported by the CLI

Records the raw answer, parsed verdict and codes, latency, tokens and cost per
case. Resumable: cases already answered without error are skipped.

Usage:
  python3 evals/run_checker.py --backend claude-cli --model claude-sonnet-5-5 \
      --prompt evals/prompts/checker-v2.md --out results/checker/sonnet-5.5_v2.jsonl
  OPENROUTER_API_KEY=... python3 evals/run_checker.py --backend openai \
      --model anthropic/claude-sonnet-5.5 --prompt ... --out ...
"""
import argparse
import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEFAULT_CASES = os.path.join(ROOT, "data", "checker", "cases.jsonl")
RULES = os.path.join(ROOT, "evals", "prompts", "rules.md")
CODES = {"VERBATIM", "INVENTED_FACT", "FACT_DISTORTED", "OMISSION", "PRONUNCIATION", "CTA",
         "SOURCE_IN_VIDEO", "VOICE", "VOICE_SPEED", "DURATION", "CHARACTER"}


def load_prompt(path):
    text = open(path, encoding="utf-8").read().replace("{rules}", open(RULES, encoding="utf-8").read().strip())
    return text, hashlib.sha256(text.encode()).hexdigest()[:12]


def parse_answer(raw):
    """Pull the JSON object out of the answer; tolerate code fences and prose."""
    m = re.search(r"\{.*\}", raw or "", re.S)
    if not m:
        return None, [], "no JSON object"
    try:
        obj = json.loads(m.group(0))
    except ValueError as e:
        return None, [], f"bad JSON: {e}"
    verdict = str(obj.get("verdict", "")).strip().lower()
    if verdict not in ("approve", "adjust"):
        return None, [], f"bad verdict {verdict!r}"
    codes = sorted({str(c).strip().upper() for c in obj.get("codes") or []} & CODES)
    return verdict, codes, None


def call(base_url, key, model, system, user, timeout=240, retries=4):
    body = json.dumps({
        "model": model,
        "temperature": 0,
        "max_tokens": 4000,
        "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
        "usage": {"include": True},
    }).encode()
    req = urllib.request.Request(base_url.rstrip("/") + "/chat/completions", data=body, headers={
        "Authorization": f"Bearer {key}", "Content-Type": "application/json",
        "X-Title": "olimach-agent-evals"})
    for attempt in range(retries + 1):
        t0 = time.time()
        try:
            with urllib.request.urlopen(req, timeout=timeout) as r:
                data = json.load(r)
            if "error" in data:
                raise RuntimeError(str(data["error"])[:300])
            return data, time.time() - t0
        except (urllib.error.HTTPError, urllib.error.URLError, TimeoutError, RuntimeError) as e:
            code = getattr(e, "code", None)
            if attempt == retries or code in (400, 401, 402, 403, 404):
                raise
            time.sleep(min(60, 4 * 2 ** attempt))


def call_claude_cli(model, system, user, timeout=600, retries=2):
    """One clean, tool-less call through the claude CLI. Returns a dict shaped like
    the OpenAI response fields we use, plus latency."""
    cwd = tempfile.mkdtemp(prefix="checker-")
    cmd = ["claude", "-p", "--model", model, "--setting-sources", "", "--strict-mcp-config",
           "--mcp-config", '{"mcpServers":{}}', "--tools", "", "--no-session-persistence",
           "--system-prompt", system, "--output-format", "json"]
    for attempt in range(retries + 1):
        t0 = time.time()
        p = subprocess.run(cmd, input=user, capture_output=True, text=True, timeout=timeout, cwd=cwd)
        latency = time.time() - t0
        try:
            d = json.loads(p.stdout)
        except ValueError:
            d = {"is_error": True, "result": (p.stderr or p.stdout)[-300:]}
        if not d.get("is_error"):
            u = d.get("usage") or {}
            tokens_in = sum(u.get(k) or 0 for k in ("input_tokens", "cache_creation_input_tokens",
                                                     "cache_read_input_tokens"))
            return {"content": d.get("result") or "", "prompt_tokens": tokens_in,
                    "completion_tokens": u.get("output_tokens"), "cost": d.get("total_cost_usd"),
                    "api_latency": (d.get("duration_api_ms") or 0) / 1000}, latency
        if attempt == retries:
            raise RuntimeError(str(d.get("result") or d.get("api_error") or "claude CLI error")[:300])
        time.sleep(10 * (attempt + 1))


def main():
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    from score import case_sha
    ap = argparse.ArgumentParser()
    ap.add_argument("--cases", default=DEFAULT_CASES)
    ap.add_argument("--prompt", required=True)
    ap.add_argument("--model", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--workers", type=int, default=4)
    ap.add_argument("--limit", type=int)
    ap.add_argument("--max-usd", type=float, default=5.0)
    ap.add_argument("--base-url", default=os.environ.get("OPENAI_BASE_URL", "https://openrouter.ai/api/v1"))
    ap.add_argument("--backend", choices=["openai", "claude-cli"], default="openai")
    a = ap.parse_args()
    key = os.environ.get("OPENROUTER_API_KEY") or os.environ.get("OPENAI_API_KEY")
    if a.backend == "openai" and not key:
        sys.exit("set OPENROUTER_API_KEY (or OPENAI_API_KEY with --base-url), or use --backend claude-cli")

    system, prompt_sha = load_prompt(a.prompt)
    cases = [json.loads(l) for l in open(a.cases, encoding="utf-8") if l.strip()]
    if a.limit:
        cases = cases[:a.limit]
    shas = {c["id"]: case_sha(c) for c in cases}
    done = {}
    if os.path.exists(a.out):
        for l in open(a.out, encoding="utf-8"):
            if l.strip():
                o = json.loads(l)
                if (not o.get("error") and o.get("prompt_sha") == prompt_sha and o.get("model") == a.model
                        and o.get("case_sha") == shas.get(o["id"])):
                    done[o["id"]] = o
    todo = [c for c in cases if c["id"] not in done]
    print(f"{len(cases)} cases, {len(done)} already done, {len(todo)} to run | prompt {prompt_sha} | {a.model}")

    lock, spent = threading.Lock(), [sum(o.get("cost_usd") or 0 for o in done.values())]
    os.makedirs(os.path.dirname(os.path.abspath(a.out)), exist_ok=True)

    def run(case):
        if spent[0] >= a.max_usd:
            return None
        user = f"REFERENCE\n\n{case['reference']}\n\n---\n\nPROPOSAL\n\n{case['candidate']}"
        rec = {"id": case["id"], "case_sha": shas[case["id"]], "model": a.model, "backend": a.backend,
               "prompt": os.path.basename(a.prompt), "prompt_sha": prompt_sha}
        try:
            if a.backend == "claude-cli":
                usage, latency = call_claude_cli(a.model, system, user)
                raw = usage["content"]
            else:
                data, latency = call(a.base_url, key, a.model, system, user)
                raw = data["choices"][0]["message"].get("content") or ""
                usage = data.get("usage") or {}
            verdict, codes, perr = parse_answer(raw)
            rec.update(verdict=verdict, codes=codes, parse_error=perr, output=raw,
                       latency_s=round(latency, 2), input_tokens=usage.get("prompt_tokens"),
                       output_tokens=usage.get("completion_tokens"), cost_usd=usage.get("cost"),
                       error=None)
        except Exception as e:  # recorded, retried on the next run
            rec.update(verdict=None, codes=[], output=None, error=f"{type(e).__name__}: {e}"[:300])
        with lock:
            spent[0] += rec.get("cost_usd") or 0
            with open(a.out, "a", encoding="utf-8") as f:
                f.write(json.dumps(rec, ensure_ascii=False) + "\n")
        return rec

    n = 0
    with ThreadPoolExecutor(max_workers=a.workers) as ex:
        for fut in as_completed([ex.submit(run, c) for c in todo]):
            rec = fut.result()
            if rec:
                n += 1
                if n % 10 == 0 or rec.get("error"):
                    print(f"  {n}/{len(todo)} spent US$ {spent[0]:.3f}" + (f" | {rec['id']}: {rec['error']}" if rec.get("error") else ""))
    print(f"done: {n} new answers, total spent US$ {spent[0]:.3f}")
    if spent[0] >= a.max_usd:
        print("stopped at --max-usd; rerun to continue")


if __name__ == "__main__":
    main()
