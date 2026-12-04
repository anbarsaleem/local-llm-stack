#!/usr/bin/env python3
"""Task-level benchmark for a llama-server OpenAI endpoint.

Measures speed (from llama-server's per-request `timings`, so queueing behind other
clients doesn't distort it) and checks correctness for each task category:

  prose      thinking off, explanatory writing (decode speed on prose)
  codegen    thinking off, a long code module (decode speed on code, MTP-friendly)
  coding     thinking on, 5 functions graded against hidden unit tests
  debug      thinking on, fix a buggy function, graded by tests
  reasoning  thinking on, 3 math/logic problems with known answers
  extract    thinking off, JSON-schema constrained extraction
  rag        thinking off, ~8K-token document Q&A (prefill + recall)
  agentic    thinking on, two multi-turn tool-calling tasks (repo fix, ops triage)
  vision     thinking off, read values off a generated bar chart
  longctx    thinking off, needle recall at 8K/32K/64K/120K (+ larger if --max-ctx allows)

Usage:
  python3 bench.py --label qwen38-27b --out results/qwen38-27b.json
  python3 bench.py --label qwen4 --out results/qwen4.json --only coding,agentic
"""
from __future__ import annotations

import argparse
import base64
import io
import json
import os
import random
import re
import statistics
import subprocess
import sys
import tempfile
import time
import urllib.request

URL = "http://localhost:8020"
THINK_MAX = 12000   # cap per thinking request; truncation is recorded, not hidden
NOTHINK_SAMPLING = {"temperature": 0.7, "top_p": 0.8, "top_k": 20, "min_p": 0.0,
                    "presence_penalty": 1.5}


def log(*a):
    print(*a, file=sys.stderr, flush=True)


def post(path: str, body: dict, timeout: int = 1800) -> dict:
    req = urllib.request.Request(URL + path, data=json.dumps(body).encode(),
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read())


def ntok(text: str) -> int:
    return len(post("/tokenize", {"content": text})["tokens"])


def chat(messages, *, think: bool, max_tokens: int, tools=None, extra=None,
         cache_prompt=True) -> dict:
    body = {"messages": messages, "max_tokens": max_tokens, "cache_prompt": cache_prompt}
    if not think:
        body["chat_template_kwargs"] = {"enable_thinking": False}
        body.update(NOTHINK_SAMPLING)
    if tools:
        body["tools"] = tools
    if extra:
        body.update(extra)
    t0 = time.time()
    r = post("/v1/chat/completions", body)
    wall = time.time() - t0
    msg = r["choices"][0]["message"]
    t = r.get("timings", {})
    reasoning = msg.get("reasoning_content") or ""
    return {
        "content": msg.get("content") or "",
        "reasoning": reasoning,
        "tool_calls": msg.get("tool_calls") or [],
        "finish": r["choices"][0].get("finish_reason"),
        "prompt_n": t.get("prompt_n"),
        "cache_n": t.get("cache_n"),
        "prompt_ms": t.get("prompt_ms"),
        "pp_tps": t.get("prompt_per_second"),
        "gen_n": t.get("predicted_n"),
        "gen_ms": t.get("predicted_ms"),
        "tg_tps": t.get("predicted_per_second"),
        "draft_n": t.get("draft_n"),
        "draft_acc": t.get("draft_n_accepted"),
        "reasoning_tok": ntok(reasoning) if reasoning else 0,
        "server_s": ((t.get("prompt_ms") or 0) + (t.get("predicted_ms") or 0)) / 1000,
        "wall_s": wall,
    }


def slim(r: dict) -> dict:
    return {k: v for k, v in r.items() if k not in ("content", "reasoning", "tool_calls")}


def last_code_block(text: str) -> str:
    """Last fenced block that defines code (skips trailing usage/doctest-only blocks)."""
    blocks = re.findall(r"```(?:python|py)?\s*\n(.*?)```", text, re.S)
    defining = [b for b in blocks if re.search(r"^\s*(def|class) ", b, re.M)]
    return (defining or blocks or [text])[-1]


def run_python(code: str, timeout: int = 20) -> tuple[bool, str]:
    with tempfile.TemporaryDirectory() as d:
        p = os.path.join(d, "t.py")
        with open(p, "w") as f:
            f.write(code)
        try:
            out = subprocess.run([sys.executable, "-I", p], cwd=d, capture_output=True,
                                 text=True, timeout=timeout)
        except subprocess.TimeoutExpired:
            return False, "timeout"
        return out.returncode == 0, (out.stdout + out.stderr)[-600:]


# ---------------------------------------------------------------- prose / codegen
PROSE = ("Explain how a household refrigerator keeps food cold, for a curious 12-year-old. "
         "Cover the refrigerant cycle, the compressor, the coils, and why the back of the "
         "fridge is warm. About 450 words, plain prose, no lists.")
CODEGEN = ("Write a complete, production-quality Python module implementing a thread-safe "
           "LRU cache with per-entry TTL expiry, size limit, hit/miss statistics, a decorator "
           "for memoizing functions, full type hints and docstrings, followed by a unittest "
           "test suite with at least 8 tests. Output only the code.")


def bench_prose(runs):
    out = []
    for i in range(runs):
        r = chat([{"role": "user", "content": PROSE}], think=False, max_tokens=900,
                 cache_prompt=False)
        out.append({"task": "prose", "run": i, "ok": len(r["content"]) > 1200, **slim(r)})
    return out


def bench_codegen(runs):
    out = []
    for i in range(runs):
        r = chat([{"role": "user", "content": CODEGEN}], think=False, max_tokens=4500,
                 cache_prompt=False)
        ok, _ = run_python(last_code_block(r["content"]) + "\n", timeout=60)
        out.append({"task": "codegen", "run": i, "ok": ok, **slim(r)})
    return out


# ---------------------------------------------------------------- coding (graded)
CODING = [
    ("merge_intervals",
     "Write a Python function `merge_intervals(intervals: list[tuple[int, int]]) -> "
     "list[tuple[int, int]]` that merges overlapping or touching closed intervals and "
     "returns them sorted. Intervals may be unsorted; (a, b) with a > b is invalid and "
     "must raise ValueError.",
     """
assert merge_intervals([]) == []
assert merge_intervals([(5,7),(1,3),(2,4)]) == [(1,4),(5,7)]
assert merge_intervals([(1,2),(2,3)]) == [(1,3)]
assert merge_intervals([(1,10),(2,3),(4,5)]) == [(1,10)]
assert merge_intervals([(3,3)]) == [(3,3)]
try:
    merge_intervals([(3,1)]); raise SystemExit('no ValueError')
except ValueError: pass
"""),
    ("parse_duration",
     "Write a Python function `parse_duration(s: str) -> int` that converts strings like "
     "'1h30m', '45s', '2d4h', '1h 5m 3s', '90m' into total seconds. Units d,h,m,s, each at "
     "most once, in descending order, optional whitespace between parts. Anything else "
     "(empty string, unknown unit, repeated or out-of-order units, missing number, negative "
     "numbers) raises ValueError.",
     """
assert parse_duration('45s') == 45
assert parse_duration('1h30m') == 5400
assert parse_duration('2d4h') == 2*86400+4*3600
assert parse_duration('1h 5m 3s') == 3903
assert parse_duration('90m') == 5400
for bad in ['', 'h', '5x', '1m1h', '1h1h', '-5s', '3']:
    try:
        parse_duration(bad); raise SystemExit('accepted ' + repr(bad))
    except ValueError: pass
"""),
    ("lru",
     "Write a Python class `LRUCache` with `__init__(self, capacity: int)`, "
     "`get(self, key) -> value or -1`, and `put(self, key, value) -> None`, all O(1), "
     "evicting the least recently used key when over capacity. Both get and put count as "
     "use. capacity <= 0 raises ValueError.",
     """
c = LRUCache(2)
c.put(1, 1); c.put(2, 2)
assert c.get(1) == 1
c.put(3, 3)
assert c.get(2) == -1
c.put(4, 4)
assert c.get(1) == -1 and c.get(3) == 3 and c.get(4) == 4
c.put(3, 30); c.put(5, 5)
assert c.get(4) == -1 and c.get(3) == 30
try:
    LRUCache(0); raise SystemExit('no ValueError')
except ValueError: pass
"""),
    ("calc",
     "Write a Python function `evaluate(expr: str) -> float` that evaluates arithmetic "
     "expressions with + - * /, parentheses, unary minus, decimal numbers and arbitrary "
     "whitespace, with normal precedence and left associativity. Do not use eval, exec, "
     "ast or compile. Malformed input raises ValueError; division by zero raises "
     "ZeroDivisionError.",
     """
import math
assert math.isclose(evaluate('1 + 2 * 3'), 7)
assert math.isclose(evaluate('(1 + 2) * 3'), 9)
assert math.isclose(evaluate('10 / 4 - 1'), 1.5)
assert math.isclose(evaluate('-(2 + 3) * -2'), 10)
assert math.isclose(evaluate('2 - 3 - 4'), -5)
assert math.isclose(evaluate(' 3.5*2 '), 7)
assert math.isclose(evaluate('8 / 2 / 2'), 2)
for bad in ['', '1 +', '(1', '1 2', '2 * * 3']:
    try:
        evaluate(bad); raise SystemExit('accepted ' + repr(bad))
    except ValueError: pass
try:
    evaluate('1/0'); raise SystemExit('no zde')
except ZeroDivisionError: pass
"""),
    ("toposort",
     "Write a Python function `topo_sort(deps: dict[str, list[str]]) -> list[str]` where "
     "deps maps each node to the nodes it depends on (nodes that appear only as "
     "dependencies are also included). Return an order where every node comes after its "
     "dependencies; among nodes that are ready at the same time, pick alphabetically "
     "smallest first. Raise ValueError if there is a cycle.",
     """
assert topo_sort({}) == []
assert topo_sort({'b': ['a'], 'c': ['b']}) == ['a', 'b', 'c']
assert topo_sort({'app': ['lib', 'util'], 'lib': ['util'], 'z': []}) == ['util', 'lib', 'app', 'z']
assert topo_sort({'d': ['b', 'c'], 'b': ['a'], 'c': ['a']}) == ['a', 'b', 'c', 'd']
try:
    topo_sort({'a': ['b'], 'b': ['a']}); raise SystemExit('no cycle error')
except ValueError: pass
"""),
]
CODING_SUFFIX = ("\n\nReturn the complete implementation in a single ```python code block. "
                 "No example usage or tests.")


def bench_coding(runs):
    out = []
    for i in range(runs):
        for name, prompt, tests in CODING:
            r = chat([{"role": "user", "content": prompt + CODING_SUFFIX}], think=True,
                     max_tokens=THINK_MAX, cache_prompt=False)
            ok, err = run_python(last_code_block(r["content"]) + "\n" + tests)
            out.append({"task": f"coding/{name}", "run": i, "ok": ok,
                        "err": "" if ok else err[-200:], **slim(r)})
            log(f"  coding/{name} run{i} ok={ok} {r['gen_n']} tok @ {r['tg_tps']:.1f} t/s")
    return out


# ---------------------------------------------------------------- debug
BUGGY = '''
def paginate(items, page, per_page):
    """Return (page_items, total_pages). Pages are 1-based. page past the end returns []."""
    if per_page <= 0 or page <= 0:
        raise ValueError("bad args")
    total_pages = len(items) // per_page
    start = page * per_page
    return items[start:start + per_page], total_pages


def moving_average(xs, window):
    """Simple moving average; returns len(xs) - window + 1 values."""
    out = []
    s = sum(xs[:window])
    for i in range(window, len(xs)):
        out.append(s / window)
        s += xs[i] - xs[i - window - 1]
    return out
'''
DEBUG_TESTS = """
assert paginate(list(range(10)), 1, 3) == ([0,1,2], 4)
assert paginate(list(range(10)), 4, 3) == ([9], 4)
assert paginate(list(range(10)), 5, 3) == ([], 4)
assert paginate([], 1, 5) == ([], 0)
assert moving_average([1,2,3,4,5], 2) == [1.5, 2.5, 3.5, 4.5]
assert moving_average([2,4,6], 3) == [4.0]
assert moving_average([1,2], 3) == []
"""
DEBUG_PROMPT = ("Our tests for this module are failing: paginate returns the wrong page and "
                "wrong page count, and moving_average gives wrong values and drops the last "
                "window. Find and fix all bugs. moving_average should return [] when the "
                "window is longer than the list. Return the full corrected module in one "
                "```python block.\n\n```python" + BUGGY + "```")


def bench_debug(runs):
    out = []
    for i in range(runs):
        r = chat([{"role": "user", "content": DEBUG_PROMPT}], think=True,
                 max_tokens=THINK_MAX, cache_prompt=False)
        ok, err = run_python(last_code_block(r["content"]) + "\n" + DEBUG_TESTS)
        out.append({"task": "debug", "run": i, "ok": ok, "err": "" if ok else err[-200:],
                    **slim(r)})
        log(f"  debug run{i} ok={ok}")
    return out


# ---------------------------------------------------------------- reasoning
REASONING = [
    ("How many positive integers less than 1000 are divisible by 3 or by 5, but not by 15?",
     "400"),
    ("Train A leaves a station at 14:15 heading east at 80 km/h. Train B leaves the same "
     "station at 15:00 heading east on a parallel track at 100 km/h. At what time (24h HH:MM) "
     "does train B draw level with train A?", "18:00"),
    ("A bag has 4 red and 6 blue marbles. You draw 3 without replacement. What is the "
     "probability that exactly 2 are red? Give a reduced fraction.", "3/10"),
]


def bench_reasoning(runs):
    out = []
    for i in range(runs):
        for q, ans in REASONING:
            r = chat([{"role": "user", "content": q + "\n\nEnd with a final line of the form "
                       "'ANSWER: <answer>'."}], think=True, max_tokens=THINK_MAX,
                     cache_prompt=False)
            m = re.findall(r"ANSWER:\s*\**\s*([^\s*]+)", r["content"])
            got = m[-1].strip().rstrip(".") if m else ""
            out.append({"task": "reasoning", "run": i, "ok": got == ans, "got": got,
                        **slim(r)})
    return out


# ---------------------------------------------------------------- structured extraction
EMAIL = """From: Dana Whitfield <dana@northwind-supply.example>
Subject: Re: order follow-up

Hi team, confirming the replacement order we discussed on the call. Please ship 12 units of
the X-400 pressure valve (part X400-PV) at the agreed $38.50 each, and 3 of the gasket kits
(GK-7) at $12 each. Our PO number is PO-88213. Deliver to the Tacoma warehouse, 4410 Port
Way, Tacoma WA 98421, no later than March 14, 2027. Net 30 terms as usual. Rush shipping is
NOT needed. Thanks! Dana"""
SCHEMA = {
    "type": "object",
    "properties": {
        "po_number": {"type": "string"},
        "contact_email": {"type": "string"},
        "items": {"type": "array", "items": {"type": "object", "properties": {
            "sku": {"type": "string"}, "qty": {"type": "integer"},
            "unit_price": {"type": "number"}},
            "required": ["sku", "qty", "unit_price"]}},
        "deliver_by": {"type": "string", "description": "ISO date YYYY-MM-DD"},
        "rush": {"type": "boolean"},
        "order_total": {"type": "number"},
    },
    "required": ["po_number", "contact_email", "items", "deliver_by", "rush", "order_total"],
}


def bench_extract(runs):
    out = []
    for i in range(runs):
        r = chat([{"role": "system", "content": "Extract order data as JSON."},
                  {"role": "user", "content": EMAIL}], think=False, max_tokens=600,
                 cache_prompt=False,
                 extra={"response_format": {"type": "json_schema", "json_schema": {
                     "name": "order", "schema": SCHEMA}}})
        try:
            d = json.loads(r["content"])
            items = sorted((x["sku"], x["qty"], float(x["unit_price"])) for x in d["items"])
            ok = (d["po_number"] == "PO-88213" and d["contact_email"].startswith("dana@")
                  and items == [("GK-7", 3, 12.0), ("X400-PV", 12, 38.5)]
                  and d["deliver_by"] == "2027-03-14" and d["rush"] is False
                  and abs(float(d["order_total"]) - 498.0) < 0.01)
        except Exception:
            ok = False
        out.append({"task": "extract", "run": i, "ok": ok, **slim(r)})
    return out


# ---------------------------------------------------------------- filler text for rag/longctx
WORDS = ("system network latency cache region shard replica cluster node service queue "
         "worker batch commit index schema ledger audit metric alert budget vendor "
         "contract invoice policy review release patch kernel driver module bridge harbor "
         "river valley summit forest meadow orchard village market lantern compass").split()


def filler_paragraph(rng: random.Random, i: int) -> str:
    sents = []
    for _ in range(rng.randint(4, 7)):
        w = rng.sample(WORDS, rng.randint(8, 14))
        sents.append(" ".join(w).capitalize() + ".")
    return f"Section {i}. " + " ".join(sents)


def build_haystack(target_tokens: int, facts: list[tuple[float, str]], seed: int = 7) -> str:
    rng = random.Random(seed)
    paras, i = [], 0
    approx = 0
    while approx < target_tokens:
        p = filler_paragraph(rng, i)
        paras.append(p)
        approx += int(len(p) / 4.6)
        i += 1
    for frac, fact in facts:
        paras.insert(int(len(paras) * frac), fact)
    return "\n\n".join(paras)


RAG_FACTS = [
    (0.15, "Operations note: the backup window for the Harbor cluster was moved to 02:40 UTC "
           "after the October incident."),
    (0.55, "Finance note: the approved cloud budget for project Lantern is 48,300 dollars "
           "per quarter."),
    (0.85, "People note: the on-call lead for the Orchard service in December is Priya "
           "Raman."),
]
RAG_Q = ("Using only the document, answer in three short lines: (1) the Harbor backup window "
         "time, (2) project Lantern's quarterly budget, (3) the December on-call lead for "
         "Orchard.")


def bench_rag(runs):
    doc = build_haystack(8000, RAG_FACTS, seed=11)
    out = []
    for i in range(runs):
        r = chat([{"role": "user", "content": f"<document>\n{doc}\n</document>\n\n{RAG_Q}"}],
                 think=False, max_tokens=200, cache_prompt=False)
        c = r["content"]
        ok = "02:40" in c and ("48,300" in c or "48300" in c) and "Priya" in c
        out.append({"task": "rag", "run": i, "ok": ok, **slim(r)})
    return out


def bench_longctx(max_ctx: int):
    sizes = [s for s in (8192, 32768, 60000, 65536, 120000, 200000, 250000) if s + 2000 <= max_ctx]
    out = []
    for size in sizes:
        code = f"{random.Random(size).randint(100000, 999999)}"
        facts = [(0.37, f"Important: the vault access code for the Meadow archive is {code}.")]
        doc = build_haystack(size, facts, seed=size)
        n = ntok(doc)
        if n < size * 0.98:  # calibrate the chars/token estimate with the real tokenizer
            doc = build_haystack(int(size * size / n * 1.03), facts, seed=size)
            n = ntok(doc)
        while n > size:  # trim to target
            doc = doc[: int(len(doc) * size / n * 0.995)]
            n = ntok(doc)
        q = "What is the vault access code for the Meadow archive? Reply with just the code."
        r = chat([{"role": "user", "content": f"{doc}\n\n{q}"}], think=False, max_tokens=64,
                 cache_prompt=False)
        ok = code in r["content"]
        # decode speed at depth: generate 256 tokens with the long prompt cached
        r2 = chat([{"role": "user", "content": f"{doc}\n\nWrite a 200-word summary of the "
                    "themes in the sections above."}], think=False, max_tokens=256,
                  cache_prompt=True)
        out.append({"task": f"longctx/{size}", "run": 0, "ok": ok, "depth_tokens": n,
                    **slim(r), "tg_tps_at_depth": r2["tg_tps"]})
        log(f"  longctx {n} tok: pp {r['pp_tps']:.0f} t/s, recall={ok}, "
            f"tg@depth {r2['tg_tps']:.1f} t/s")
    return out


# ---------------------------------------------------------------- vision
def make_chart() -> str:
    from PIL import Image, ImageDraw
    data = [("North", 42), ("South", 77), ("East", 58), ("West", 31)]
    img = Image.new("RGB", (640, 400), "white")
    d = ImageDraw.Draw(img)
    d.text((220, 10), "Q3 sales by region (units)", fill="black")
    for i, (name, v) in enumerate(data):
        x = 80 + i * 130
        d.rectangle([x, 350 - v * 4, x + 70, 350], fill=(60, 110, 200))
        d.text((x + 20, 355), name, fill="black")
        d.text((x + 25, 335 - v * 4), str(v), fill="black")
    buf = io.BytesIO()
    img.save(buf, "PNG")
    return base64.b64encode(buf.getvalue()).decode()


def bench_vision(runs):
    b64 = make_chart()
    out = []
    for i in range(runs):
        r = chat([{"role": "user", "content": [
            {"type": "image_url", "image_url": {"url": f"data:image/png;base64,{b64}"}},
            {"type": "text", "text": "Which region has the highest value, what is it, and "
             "what is the sum of all four values? One line."}]}],
            think=False, max_tokens=200, cache_prompt=False)
        c = r["content"]
        ok = "South" in c and "77" in c and "208" in c
        out.append({"task": "vision", "run": i, "ok": ok, "answer": c[:160], **slim(r)})
    return out


# ---------------------------------------------------------------- agentic
AGENT_SYSTEM_PAD = build_haystack(3500, [], seed=3)  # stands in for Hermes' context files


def tool(name, desc, props, req):
    return {"type": "function", "function": {"name": name, "description": desc,
            "parameters": {"type": "object", "properties": props, "required": req}}}


REPO = {
    "shop/pricing.py": '''from decimal import Decimal, ROUND_HALF_UP


def apply_discount(price: Decimal, percent: int) -> Decimal:
    """Return price after a percentage discount, rounded to cents (half up)."""
    if not 0 <= percent <= 100:
        raise ValueError("percent out of range")
    discounted = price * (100 - percent) / 100
    return discounted.quantize(Decimal("0.01"))


def cart_total(lines: list[tuple[Decimal, int]], percent: int = 0) -> Decimal:
    """Sum of unit_price * qty over lines, then discount applied once."""
    total = Decimal("0")
    for unit, qty in lines:
        total = unit * qty
    return apply_discount(total, percent)
''',
    "shop/__init__.py": "",
    "tests/test_pricing.py": '''from decimal import Decimal
from shop.pricing import apply_discount, cart_total


def test_discount_rounds_half_up():
    assert apply_discount(Decimal("10.05"), 50) == Decimal("5.03")


def test_cart_total_sums_lines():
    lines = [(Decimal("2.50"), 2), (Decimal("1.00"), 3)]
    assert cart_total(lines) == Decimal("8.00")


def test_cart_total_discount():
    lines = [(Decimal("10.00"), 1), (Decimal("5.00"), 2)]
    assert cart_total(lines, 10) == Decimal("18.00")
''',
    "README.md": "Tiny shop pricing library. Run tests with run_tests.\n",
}
RUN_TESTS_HARNESS = r'''
import sys, traceback, importlib
sys.path.insert(0, ".")
mod = importlib.import_module("tests.test_pricing")
fails = 0
for name in dir(mod):
    if name.startswith("test_"):
        try:
            getattr(mod, name)(); print("PASS", name)
        except Exception as e:
            fails += 1; print("FAIL", name, type(e).__name__, e)
print("FAILED" if fails else "ALL PASSED", fails)
'''

REPO_TOOLS = [
    tool("list_files", "List files in the repository.", {}, []),
    tool("read_file", "Read a file.", {"path": {"type": "string"}}, ["path"]),
    tool("write_file", "Overwrite a file with new content.",
         {"path": {"type": "string"}, "content": {"type": "string"}}, ["path", "content"]),
    tool("run_tests", "Run the test suite and return the output.", {}, []),
]


def repo_exec(fs, name, args):
    if name == "list_files":
        return "\n".join(sorted(fs))
    if name == "read_file":
        return fs.get(args.get("path", ""), "ERROR: no such file")
    if name == "write_file":
        fs[args["path"]] = args["content"]
        return "ok"
    if name == "run_tests":
        with tempfile.TemporaryDirectory() as d:
            for p, c in fs.items():
                os.makedirs(os.path.join(d, os.path.dirname(p)), exist_ok=True)
                with open(os.path.join(d, p), "w") as f:
                    f.write(c)
            open(os.path.join(d, "tests", "__init__.py"), "a").close()
            with open(os.path.join(d, "_run.py"), "w") as f:
                f.write(RUN_TESTS_HARNESS)
            o = subprocess.run([sys.executable, "-I", "_run.py"], cwd=d, capture_output=True,
                               text=True, timeout=30)
            return (o.stdout + o.stderr)[-1500:]
    return f"ERROR: unknown tool {name}"


OPS_TOOLS = [
    tool("list_services", "List services and their status.", {}, []),
    tool("get_logs", "Fetch recent log lines for a service.",
         {"service": {"type": "string"}, "lines": {"type": "integer"}}, ["service"]),
    tool("disk_usage", "Show disk usage for a host.", {"host": {"type": "string"}}, ["host"]),
    tool("clean_tmp", "Delete files under /tmp on a host older than N days.",
         {"host": {"type": "string"}, "older_than_days": {"type": "integer"}},
         ["host", "older_than_days"]),
    tool("restart_service", "Restart a service.", {"service": {"type": "string"}}, ["service"]),
    tool("send_report", "Send the final incident report to the user.",
         {"text": {"type": "string"}}, ["text"]),
]


def ops_exec(state, name, args):
    state["calls"].append((name, args))
    if name == "list_services":
        st = "running" if state["restarted"] else "crashloop"
        return json.dumps([{"name": "api-gateway", "host": "web1", "status": "running"},
                           {"name": "payments-worker", "host": "batch2", "status": st},
                           {"name": "search-indexer", "host": "batch2", "status": "running"},
                           {"name": "mailer", "host": "web1", "status": "running"}])
    if name == "get_logs":
        if args.get("service") == "payments-worker":
            return ("2026-12-04T09:12:01 INFO starting payments-worker v4.2\n"
                    "2026-12-04T09:12:02 ERROR write /tmp/pw-spool/batch-77812.json: "
                    "no space left on device\n2026-12-04T09:12:02 FATAL spool unavailable, "
                    "exiting (code 74)") * 2
        return "INFO healthy"
    if name == "disk_usage":
        if args.get("host") == "batch2":
            pct = "61%" if state["cleaned"] else "100%"
            return f"/ 120G used {pct}; largest: /tmp 46G (old spool files)"
        return "/ 120G used 38%"
    if name == "clean_tmp":
        if args.get("host") == "batch2":
            state["cleaned"] = True
            return "removed 18,402 files, freed 47G"
        return "removed 0 files"
    if name == "restart_service":
        if args.get("service") == "payments-worker":
            if not state["cleaned"]:
                return "restarted; service crashed again after 2s (exit 74)"
            state["restarted"] = True
            return "restarted; healthy"
        return "restarted"
    if name == "send_report":
        state["report"] = args.get("text", "")
        return "sent"
    return "ERROR: unknown tool"


def agent_loop(system, user, tools, executor, state, max_turns=16):
    msgs = [{"role": "system", "content": system}, {"role": "user", "content": user}]
    turns, steps, bad_calls = 0, [], 0
    t0 = time.time()
    while turns < max_turns:
        turns += 1
        r = chat(msgs, think=True, max_tokens=THINK_MAX, tools=tools)
        steps.append(slim(r))
        if not r["tool_calls"]:
            msgs.append({"role": "assistant", "content": r["content"]})
            break
        msgs.append({"role": "assistant", "content": r["content"] or "",
                     "reasoning_content": r["reasoning"], "tool_calls": r["tool_calls"]})
        for tc in r["tool_calls"]:
            fn = tc["function"]["name"]
            try:
                args = json.loads(tc["function"].get("arguments") or "{}")
                res = executor(state, fn, args)
            except Exception as e:  # malformed args count against the model
                bad_calls += 1
                res = f"ERROR: {e}"
            msgs.append({"role": "tool", "tool_call_id": tc.get("id", ""), "content": res})
    return {
        "turns": turns, "bad_calls": bad_calls, "task_s": time.time() - t0,
        "server_s": sum(s["server_s"] for s in steps),
        "gen_tok": sum(s["gen_n"] or 0 for s in steps),
        "reasoning_tok": sum(s["reasoning_tok"] for s in steps),
        "prompt_tok": sum(s["prompt_n"] or 0 for s in steps),
        "tg_tps": statistics.mean(s["tg_tps"] for s in steps if s["tg_tps"]),
        "pp_tps": statistics.mean(s["pp_tps"] for s in steps if s["pp_tps"]),
        "draft_n": sum(s["draft_n"] or 0 for s in steps),
        "draft_acc": sum(s["draft_acc"] or 0 for s in steps),
        "steps": steps,
    }


AGENT_SYS = ("You are a careful autonomous engineering agent. Use the tools to complete the "
             "task; do not ask the user questions. When finished, reply with a short summary "
             "and no tool call.\n\nBackground reference material (may be irrelevant):\n"
             + AGENT_SYSTEM_PAD)


def bench_agentic(runs):
    out = []
    for i in range(runs):
        fs = dict(REPO)
        res = agent_loop(AGENT_SYS, "The pricing tests are failing. Find the bugs in the "
                         "shop package and fix them so every test passes. Do not edit tests.",
                         REPO_TOOLS, lambda st, n, a: repo_exec(fs, n, a), {})
        ok = ("ALL PASSED" in repo_exec(fs, "run_tests", {})
              and fs["tests/test_pricing.py"] == REPO["tests/test_pricing.py"])
        out.append({"task": "agentic/repo-fix", "run": i, "ok": ok, **res})
        log(f"  agentic/repo-fix run{i} ok={ok} turns={res['turns']} {res['task_s']:.0f}s")

        st = {"calls": [], "cleaned": False, "restarted": False, "report": ""}
        res = agent_loop(AGENT_SYS, "payments-worker is down. Diagnose the root cause, fix "
                         "it safely, confirm it is healthy, then send me a short incident "
                         "report with the send_report tool.", OPS_TOOLS, ops_exec, st)
        rep = st["report"].lower()
        ok = st["cleaned"] and st["restarted"] and ("disk" in rep or "space" in rep)
        out.append({"task": "agentic/ops-triage", "run": i, "ok": ok, **res})
        log(f"  agentic/ops-triage run{i} ok={ok} turns={res['turns']} {res['task_s']:.0f}s")
    return out


SUITES = {
    "prose": lambda a: bench_prose(a.runs),
    "codegen": lambda a: bench_codegen(a.runs),
    "coding": lambda a: bench_coding(a.think_runs),
    "debug": lambda a: bench_debug(a.think_runs + 1),
    "reasoning": lambda a: bench_reasoning(a.think_runs),
    "extract": lambda a: bench_extract(a.runs),
    "rag": lambda a: bench_rag(a.runs),
    "vision": lambda a: bench_vision(a.runs),
    "agentic": lambda a: bench_agentic(a.think_runs),
    "longctx": lambda a: bench_longctx(a.max_ctx),
}


def main():
    global URL
    ap = argparse.ArgumentParser()
    ap.add_argument("--url", default=URL)
    ap.add_argument("--label", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--only", default=",".join(SUITES))
    ap.add_argument("--runs", type=int, default=3)
    ap.add_argument("--think-runs", type=int, default=2)
    ap.add_argument("--max-ctx", type=int, default=0, help="default: server n_ctx")
    a = ap.parse_args()
    URL = a.url
    props = json.loads(urllib.request.urlopen(URL + "/props").read())
    a.max_ctx = a.max_ctx or props["default_generation_settings"]["n_ctx"]
    result = {"label": a.label, "props": {"build": props.get("build_info"),
              "model": props.get("model_path"), "n_ctx": a.max_ctx},
              "started": time.strftime("%Y-%m-%d %H:%M:%S"), "records": []}
    if os.path.exists(a.out):  # resume / merge suites
        old = json.load(open(a.out))
        result["records"] = [r for r in old["records"]
                             if r["task"].split("/")[0] not in a.only.split(",")]
    for name in a.only.split(","):
        log(f"[{a.label}] {name} ...")
        t0 = time.time()
        recs = SUITES[name](a)
        result["records"].extend(recs)
        log(f"[{a.label}] {name} done in {time.time() - t0:.0f}s "
            f"({sum(r['ok'] for r in recs)}/{len(recs)} ok)")
        os.makedirs(os.path.dirname(os.path.abspath(a.out)), exist_ok=True)
        json.dump(result, open(a.out, "w"), indent=1)


if __name__ == "__main__":
    main()
