#!/usr/bin/env python3
"""Summarize bench.py results for two models side by side (markdown to stdout)."""
from __future__ import annotations

import json
import statistics as st
import sys

A, B = (json.load(open(p)) for p in sys.argv[1:3])


def med(xs):
    xs = [x for x in xs if x is not None]
    return st.median(xs) if xs else None


def group(res, prefix):
    return [r for r in res["records"] if r["task"] == prefix or r["task"].startswith(prefix + "/")]


def fmt(x, nd=1):
    return "-" if x is None else (f"{x:,.{nd}f}" if isinstance(x, float) else f"{x:,}")


def acc(rs):
    return "-" if not rs else f"{sum(r['ok'] for r in rs)}/{len(rs)}"


def mtp(rs):
    d = sum(r.get("draft_n") or 0 for r in rs)
    a = sum(r.get("draft_acc") or 0 for r in rs)
    return f"{100 * a / d:.0f}%" if d else "-"


def row(name, ra, rb):
    def cells(rs):
        if not rs:
            return ["-"] * 6
        task_s = [r.get("task_s") or r.get("server_s") for r in rs]
        return [fmt(med([r.get("pp_tps") for r in rs]), 0), fmt(med([r.get("tg_tps") for r in rs])),
                mtp(rs), fmt(med([r.get("gen_tok") or r.get("gen_n") for r in rs]), 0),
                fmt(med(task_s)), acc(rs)]
    return f"| {name} | " + " | ".join(cells(ra)) + " | " + " | ".join(cells(rb)) + " |"


cats = [("Chat / prose (think off)", "prose"), ("Code generation (think off)", "codegen"),
        ("Coding, graded (think on)", "coding"), ("Debugging (think on)", "debug"),
        ("Math / reasoning (think on)", "reasoning"), ("JSON extraction (think off)", "extract"),
        ("RAG ~8K doc (think off)", "rag"), ("Vision (think off)", "vision"),
        ("Agentic: repo fix", "agentic/repo-fix"), ("Agentic: ops triage", "agentic/ops-triage")]
la, lb = A["label"], B["label"]
cols = "prefill t/s | decode t/s | MTP acc | out tok | time s | pass"
print(f"| Task | {la}: {cols} | {lb}: {cols} |")
print("|---" * 13 + "|")
for name, key in cats:
    print(row(name, group(A, key), group(B, key)))

print("\n### Agentic detail (median per task run)\n")
print("| Task | Model | turns | reasoning tok | total out tok | prompt tok | task time s | bad tool calls |")
print("|---|---|---|---|---|---|---|---|")
for key in ("agentic/repo-fix", "agentic/ops-triage"):
    for res in (A, B):
        rs = group(res, key)
        if rs:
            print(f"| {key.split('/')[1]} | {res['label']} | {fmt(med([r['turns'] for r in rs]))} | "
                  f"{fmt(med([r['reasoning_tok'] for r in rs]), 0)} | {fmt(med([r['gen_tok'] for r in rs]), 0)} | "
                  f"{fmt(med([r['prompt_tok'] for r in rs]), 0)} | {fmt(med([r['task_s'] for r in rs]))} | "
                  f"{sum(r['bad_calls'] for r in rs)} |")

print("\n### Thinking-task detail (median per request)\n")
print("| Task | Model | reasoning tok | total out tok | decode t/s | time s | truncated |")
print("|---|---|---|---|---|---|---|")
for key in ("coding", "debug", "reasoning"):
    for res in (A, B):
        rs = group(res, key)
        if rs:
            print(f"| {key} | {res['label']} | {fmt(med([r['reasoning_tok'] for r in rs]), 0)} | "
                  f"{fmt(med([r['gen_n'] for r in rs]), 0)} | {fmt(med([r['tg_tps'] for r in rs]))} | "
                  f"{fmt(med([r['server_s'] for r in rs]))} | {sum(r['finish'] == 'length' for r in rs)} |")

print("\n### Long context (needle recall, think off)\n")
print("| Depth (tokens) | Model | prefill t/s | time to first token s | decode t/s at depth | recall |")
print("|---|---|---|---|---|---|")
sizes = sorted({r["task"] for res in (A, B) for r in group(res, "longctx")},
               key=lambda t: int(t.split("/")[1]))
for t in sizes:
    for res in (A, B):
        rs = [r for r in res["records"] if r["task"] == t]
        for r in rs:
            print(f"| {fmt(r['depth_tokens'])} | {res['label']} | {fmt(r['pp_tps'], 0)} | "
                  f"{fmt(r['prompt_ms'] / 1000)} | {fmt(r['tg_tps_at_depth'])} | {'yes' if r['ok'] else 'NO'} |")
        if not rs:
            print(f"| {t.split('/')[1]} | {res['label']} | - | - | - | not run (over its n_ctx or not measured) |")
