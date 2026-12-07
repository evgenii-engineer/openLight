#!/usr/bin/env python3
"""Compare FAST (router) candidates from llmbench JSONL runs.

Usage: python3 -I fastcmp.py results.jsonl [--fails] [--phase warm]

Per label it reports routing accuracy (the same "completed" measure as the
original 26/32 baseline), routing-only accuracy (decision right, ignoring the
executed skill's reply), latency of the FAST classifier calls, TTFT, gen
tok/s, JSON validity of structured calls, Russian-language misses and the
largest prompt seen (to catch truncation at num_ctx).
"""
import json
import re
import sys
from collections import defaultdict

CYR = re.compile("[а-яА-ЯёЁ]")


def pct(values, p):
    if not values:
        return float("nan")
    values = sorted(values)
    k = (len(values) - 1) * p
    lo, hi = int(k), min(int(k) + 1, len(values) - 1)
    return values[lo] + (values[hi] - values[lo]) * (k - lo)


def main():
    path = sys.argv[1]
    show_fails = "--fails" in sys.argv
    phase = "warm"
    if "--phase" in sys.argv:
        phase = sys.argv[sys.argv.index("--phase") + 1]
    rows, summaries = [], {}
    for line in open(path):
        line = line.strip()
        if not line:
            continue
        r = json.loads(line)
        if r.get("summary"):
            summaries[r["label"]] = r
        elif r.get("phase") == phase and r.get("kind") in ("route", "exec"):
            rows.append(r)

    by = defaultdict(list)
    for r in rows:
        by[r["label"]].append(r)

    hdr = ("label", "acc", "route-only", "ru miss", "json ok", "llm calls",
           "call p50", "call p95", "route e2e p50", "route e2e p95",
           "ttft p50", "gen tok/s", "max prompt", "peak MB")
    print("| " + " | ".join(hdr) + " |")
    print("|" + "---|" * len(hdr))
    for label, rs in by.items():
        smry = summaries.get(label, {})
        fast = smry.get("fast_model") or None
        n = len(rs)
        acc = sum(r["completed"] for r in rs)
        ronly = sum(r["selection_ok"] and r["args_ok"] and not r["hallucinated"] for r in rs)
        ru = [r for r in rs if CYR.search(r.get("text", ""))]
        ru_miss = sum(not r["completed"] for r in ru)
        calls, ttft, ev_t, ev_ms, jv, prompts = [], [], 0, 0.0, [], []
        route_e2e = []
        for r in rs:
            fc = [c for c in r.get("calls") or [] if c.get("path") == "/api/generate" and c.get("json_valid") is not None]
            if fast:
                fc = [c for c in fc if c["model"] == fast]
            for c in fc:
                calls.append(c["wall_ms"])
                ttft.append(c["ttft_ms"])
                ev_t += c["eval_tokens"]
                ev_ms += c["eval_ms"]
                jv.append(c["json_valid"])
                prompts.append(c["prompt_tokens"])
            if r["kind"] == "route" or not fc:
                pass
            # Routing time = everything before a skill executes: the e2e of
            # a route-only scenario, or the classifier calls of an exec one.
            route_e2e.append(r["e2e_ms"] if r["kind"] == "route" else sum(c["wall_ms"] for c in fc))
        tok_s = ev_t / (ev_ms / 1000) if ev_ms else float("nan")
        print("| " + " | ".join([
            label, f"{acc}/{n}", f"{ronly}/{n}", f"{ru_miss}/{len(ru)}",
            f"{sum(jv)}/{len(jv)}", str(len(calls)),
            f"{pct(calls, .5):.0f}", f"{pct(calls, .95):.0f}",
            f"{pct(route_e2e, .5):.0f}", f"{pct(route_e2e, .95):.0f}",
            f"{pct(ttft, .5):.0f}", f"{tok_s:.1f}", str(max(prompts) if prompts else 0),
            f"{smry.get('peak_used_mb', 0) - smry.get('idle_used_mb', 0):+.0f}",
        ]) + " |")

    if show_fails:
        for label, rs in by.items():
            print(f"\n## {label}")
            for r in rs:
                if r["completed"]:
                    continue
                bad = [c for c in r.get("calls") or [] if c.get("json_valid") is False]
                print(f"- {r['id']}: «{r.get('text','')}» → skill={r.get('skill')!r} args={r.get('args')} "
                      f"clarify={r.get('clarify')} err={r.get('error','')[:80]!r}"
                      + (f" BADJSON={bad[0].get('response','')[:120]!r}" if bad else ""))


if __name__ == "__main__":
    main()
