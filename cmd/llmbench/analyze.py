#!/usr/bin/env python3
"""Summarise llmbench JSONL results into per-configuration tables.

Usage: python3 -I analyze.py results.jsonl [--md]
"""
import json
import statistics
import sys
from collections import defaultdict


def pct(values, p):
    if not values:
        return float("nan")
    values = sorted(values)
    k = (len(values) - 1) * p
    lo, hi = int(k), min(int(k) + 1, len(values) - 1)
    return values[lo] + (values[hi] - values[lo]) * (k - lo)


def main():
    path = sys.argv[1]
    rows, summaries = [], {}
    with open(path) as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            r = json.loads(line)
            if r.get("summary"):
                summaries[r["label"]] = r
            else:
                rows.append(r)

    by = defaultdict(list)
    for r in rows:
        by[(r["label"], r["phase"])].append(r)

    labels = list(dict.fromkeys(r["label"] for r in rows))
    out = []
    hdr = ("config", "phase", "n", "e2e_p50", "e2e_p95", "e2e_mean", "ttft_p50", "ttft_p95",
           "pp_tok_s", "gen_tok_s", "load_ms_sum", "sel_acc", "args_acc", "json_ok", "done",
           "halluc", "retries")
    out.append(hdr)
    for label in labels:
        for phase in ("cold", "warm"):
            rs = by.get((label, phase))
            if not rs:
                continue
            # LLM-dependent scenarios only for latency: skip pure rule hits (no LLM calls)
            e2e = [r["e2e_ms"] for r in rs if r.get("calls")]
            ttft = [r["ttft_ms"] for r in rs if r.get("calls") and r.get("ttft_ms")]
            pp_tok = sum(c["prompt_tokens"] for r in rs for c in r.get("calls") or [])
            pp_ms = sum(c["prompt_ms"] for r in rs for c in r.get("calls") or [])
            gen_tok = sum(c["eval_tokens"] for r in rs for c in r.get("calls") or [])
            gen_ms = sum(c["eval_ms"] for r in rs for c in r.get("calls") or [])
            load = sum(c["load_ms"] for r in rs for c in r.get("calls") or [])
            sel = [r for r in rs if r["kind"] in ("route", "exec", "tools")]
            argsc = [r for r in rs if r["kind"] in ("route", "tools") and r["category"] in (
                "tool-args", "native-single", "native-multi", "native-error")]
            js = [r for r in rs if r.get("json_valid") is not None]
            out.append((
                label, phase, len(rs),
                f"{pct(e2e, .5):.0f}", f"{pct(e2e, .95):.0f}", f"{statistics.mean(e2e):.0f}" if e2e else "-",
                f"{pct(ttft, .5):.0f}", f"{pct(ttft, .95):.0f}",
                f"{pp_tok / pp_ms * 1000:.0f}" if pp_ms else "-",
                f"{gen_tok / gen_ms * 1000:.1f}" if gen_ms else "-",
                f"{load:.0f}",
                f"{sum(r['selection_ok'] for r in sel)}/{len(sel)}",
                f"{sum(r['args_ok'] for r in argsc)}/{len(argsc)}",
                f"{sum(r['json_valid'] for r in js)}/{len(js)}",
                f"{sum(r['completed'] for r in rs)}/{len(rs)}",
                str(sum(r["hallucinated"] for r in rs)),
                str(sum(r["retries"] for r in rs)),
            ))
    widths = [max(len(str(row[i])) for row in out) for i in range(len(hdr))]
    md = "--md" in sys.argv
    for i, row in enumerate(out):
        if md:
            print("| " + " | ".join(str(c) for c in row) + " |")
            if i == 0:
                print("|" + "|".join("---" for _ in row) + "|")
        else:
            print("  ".join(str(c).ljust(widths[j]) for j, c in enumerate(row)))

    print()
    print("memory / startup")
    for label in labels:
        s = summaries.get(label)
        if not s:
            continue
        ps = json.loads(s["ps"] or "{}").get("models", [])
        resident = ", ".join(f"{m['name']} {m.get('size', 0) / 2**30:.2f}GiB ctx={m.get('context_length')}" for m in ps)
        print(f"  {label}: idle {s['idle_used_mb']:.0f} MB, peak {s['peak_used_mb']:.0f} MB "
              f"(+{s['peak_used_mb'] - s['idle_used_mb']:.0f}), swap {s['swap_base_mb']:.0f}->{s['swap_peak_mb']:.0f} MB; resident: {resident}")

    print()
    print("per-category completion (warm)")
    cats = sorted({r["category"] for r in rows})
    print("  " + "category".ljust(18) + "".join(l[:16].ljust(18) for l in labels))
    for c in cats:
        line = "  " + c.ljust(18)
        for label in labels:
            rs = [r for r in by.get((label, "warm"), []) if r["category"] == c]
            line += (f"{sum(r['completed'] for r in rs)}/{len(rs)}" if rs else "-").ljust(18)
        print(line)

    print()
    print("per-kind warm e2e p50 / p95 (ms)")
    kinds = ["route", "exec", "history", "distill", "summarize", "tools"]
    for label in labels:
        parts = []
        for k in kinds:
            v = [r["e2e_ms"] for r in by.get((label, "warm"), []) if r["kind"] == k and r.get("calls")]
            if v:
                parts.append(f"{k} {pct(v, .5):.0f}/{pct(v, .95):.0f}")
        print(f"  {label}: " + "; ".join(parts))

    if "--fails" in sys.argv:
        print()
        for r in rows:
            if r["phase"] == "warm" and not r["completed"]:
                print(f"  FAIL {r['label']} {r['id']}: skill={r.get('skill')} args={r.get('args')} calls={r.get('tool_calls')} "
                      f"reply={(r.get('reply') or '')[:140]!r} err={r.get('error', '')[:100]}")


if __name__ == "__main__":
    main()
