#!/usr/bin/env python3
"""Hostile smoke check on a built CLI binary: bounded runs must reach loops and stop cleanly.

Usage: python3 scripts/hostile_smoke.py .work/bs-check
Scratch scripts are written under .work/hostile-smoke/ (git-ignored, no /tmp use).
"""
import subprocess
import sys
import time
from pathlib import Path

root = Path(__file__).resolve().parent.parent
binary = Path(sys.argv[1]) if len(sys.argv) > 1 else root / ".work/bs-check"
scratch = root / ".work/hostile-smoke"
scratch.mkdir(parents=True, exist_ok=True)

arr10k = ",".join(["1"] * 10_000)
cases = [
    ("store_loop", f"let a=[{arr10k}]\nloop {{ a[5] = 1 }}"),
    ("map_loop", f"let a=[{arr10k}]\nloop {{ a.map({{ x => x }}) }}"),
    ("map_big_loop", f"let a=[{arr10k}]\nlet b=a\nloop {{ a==b }}"),
    ("insert_front", "let a=[]\nloop { a.insert(0, 1) }"),
    ("map_grow", 'let m=#{}\nlet i=0\nloop { m.insert("k$i", i)\ni+=1 }'),
    ("count_infinite", "let s=0\nloop { s += 1 }"),
    ("string_doubling", 'let s="x"\nloop { s=s+s }'),
    ("recurse", "fn f(n) { f(n + 1) }\nf(0)"),
    ("catch_limit_loop", "try { while true {} } catch (e) { 1 }"),
]

# Bounded step cap chosen so every setup completes (reaches loop) before the limit stops the loop.
MAX_STEPS = "3000000"
MAX_MEMORY = "33554432"  # 32 MiB for smoke runs so memory bombs stop quickly too


def run_case(item):
    name, src = item
    p = scratch / f"{name}.bs"
    p.write_text(src)
    # Wall time is informational only. `timeout` is solely a generous hang guard (never a pass/fail timing gate).
    t0 = time.monotonic()
    try:
        proc = subprocess.run(
            [str(binary), "--max-steps", MAX_STEPS, "--max-memory", MAX_MEMORY, str(p)],
            capture_output=True,
            timeout=60,
        )
    except subprocess.TimeoutExpired:
        return name, -1, -1.0, False, ["hang guard timeout expired"]
    dt = time.monotonic() - t0
    stderr_lines = proc.stderr.decode("utf-8", "replace").splitlines()
    limit_seen = any("limit exceeded" in line for line in stderr_lines)
    ok = proc.returncode in (0, 1) and (limit_seen or name == "recurse")
    return name, proc.returncode, round(dt, 3), ok, stderr_lines[:1]


results = [run_case(c) for c in cases]

bad = [r for r in results if not r[3]]
for r in results:
    print(f"{'ok' if r[3] else 'BAD'} {r[0]:18} rc={r[1]} {r[2]}s {r[4]}")
if bad:
    sys.exit(1)
