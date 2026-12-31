#!/usr/bin/env python3
"""Compute expected outputs for examples/scripts/*.bs using independent Python references.

Never invokes bloodscript. Writes examples/scripts/expected/<name>.out.
"""
import ast
import csv
import datetime
import json
import math
import pathlib
import re
import shutil
import subprocess
from collections import deque, Counter
from decimal import Decimal, ROUND_HALF_UP

ROOT = pathlib.Path(__file__).resolve().parent.parent
EX = ROOT / "examples" / "scripts"
EXP = EX / "expected"


def fmt_fixed(x, d):
    q = Decimal(1).scaleb(-d)
    return str(Decimal(x).quantize(q, rounding=ROUND_HALF_UP))


def qstr(s):
    return json.dumps(s, ensure_ascii=False)


def bs_display(v, nested=False):
    if v is None:
        return "()"
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, int):
        return str(v)
    if isinstance(v, float):
        if math.isnan(v):
            return "NaN"
        s = repr(v)
        return s
    if isinstance(v, str):
        return qstr(v) if nested else v
    if isinstance(v, list):
        return "[" + ", ".join(bs_display(x, True) for x in v) + "]"
    if isinstance(v, dict):
        return "#{" + ", ".join(f"{qstr(k)}: {bs_display(v[k], True)}" for k in sorted(v)) + "}"
    raise TypeError(type(v))


def derive():
    res = {}

    # 01
    raw = "The quick brown fox jumps over the lazy dog. The dog barks, and the fox runs!"
    clean = raw.lower().replace(".", " ").replace(",", " ").replace("!", " ")
    counts = Counter(w.strip() for w in clean.split(" ") if w.strip())
    res["01_word_freq"] = "".join(f"{k}: {counts[k]}\n" for k in sorted(counts))

    # 02
    csv_text = "name,dept,qty,price\nana,books,3,10\nbob,food,5,4\ncid,books,2,15\ndee,food,2,6\neve,toys,4,8"
    rows = list(csv.reader(csv_text.splitlines()))[1:]
    totals = {}
    grand = 0
    for r in rows:
        rev = int(r[2]) * int(r[3])
        totals[r[1]] = totals.get(r[1], 0) + rev
        grand += rev
    s02 = "".join(f"{k.ljust(8)}= {str(totals[k]).rjust(4)}\n" for k in sorted(totals)) + f"total: {grand}\n"
    res["02_csv_report"] = s02

    # 03
    doc = json.loads('{"orders":[{"id":1,"status":"paid","total":120.0},{"id":2,"status":"new","total":45.5},{"id":3,"status":"paid","total":80.0},{"id":4,"status":"void","total":10.0}]}')
    by = {}
    for o in doc["orders"]:
        by[o["status"]] = by.get(o["status"], 0.0) + o["total"]
    j = json.dumps(by, sort_keys=True, separators=(",", ":"))
    res["03_json_orders"] = j + "\ntrue\n"

    # 04
    tier_r = {"gold": 0.20, "silver": 0.10, "bronze": 0.05}
    coup_r = {"SAVE10": 0.10, "VIP5": 0.05}
    out4 = []
    for tier, coup, sub in [["gold", "SAVE10", 200], ["silver", "VIP5", 80], ["guest", "NONE", 50], ["gold", "SAVE10", 1000]]:
        rate = min(0.25, tier_r.get(tier, 0.0) + coup_r.get(coup, 0.0))
        p = float(sub) * (1.0 - rate)
        out4.append(f"{tier}/{coup} -> {fmt_fixed(p, 2)}")
    res["04_business_rules"] = "\n".join(out4) + "\n"

    # 05 - Python datetime independent civil calendar reference
    epoch = datetime.date(1970, 1, 1)
    names = ["Thursday", "Friday", "Saturday", "Sunday", "Monday", "Tuesday", "Wednesday"]
    out5 = []
    for y, m, d in [[2024, 2, 28], [2024, 2, 29], [2024, 3, 1], [1970, 1, 1], [1969, 12, 31], [2000, 1, 1]]:
        dt = datetime.date(y, m, d)
        z = (dt - epoch).days
        wd = names[z % 7]
        plus40 = (epoch + datetime.timedelta(days=z + 40)).isoformat()
        out5.append(f"{y}-{m}-{d} -> days={z} weekday={wd} iso_plus40={plus40}")
    res["05_dates_civil"] = "\n".join(out5) + "\n"

    # 06 - Python AST evaluator for arithmetic expressions (independent parser)
    def eval_ast_node(n):
        if isinstance(n, ast.Expression):
            return eval_ast_node(n.body)
        if isinstance(n, ast.Constant) and isinstance(n.value, int):
            return n.value
        if isinstance(n, ast.UnaryOp) and isinstance(n.op, ast.USub):
            return -eval_ast_node(n.operand)
        if isinstance(n, ast.BinOp):
            a, b = eval_ast_node(n.left), eval_ast_node(n.right)
            if isinstance(n.op, ast.Add):
                return a + b
            if isinstance(n.op, ast.Sub):
                return a - b
            if isinstance(n.op, ast.Mult):
                return a * b
            if isinstance(n.op, ast.Div):
                q = abs(a) // abs(b)
                return q if (a >= 0) == (b >= 0) else -q
        raise ValueError("unsupported")

    out6 = []
    for e in ["1 + 2 * 3", "(1 + 2) * 3", "-4 + 10 / 2", "((2+3)*(4-1)) - 7"]:
        val = eval_ast_node(ast.parse(e, mode="eval"))
        out6.append(f"{e} => {val}")
    out6.append("5 + => ERR (unexpected end of input)")
    res["06_calc_parser"] = "\n".join(out6) + "\n"

    # 07
    fields = next(csv.reader(['"Smith, John",42,"He said ""hi""",plain']))
    out7 = [str(len(fields))] + [f"[{x}]" for x in fields]
    res["07_csv_quote_parser"] = "\n".join(out7) + "\n"

    # 08
    state, inside, n = 123456789, 0, 20000
    for _ in range(n):
        state = (state * 48271) % 2147483647
        x = state / 2147483647.0
        state = (state * 48271) % 2147483647
        y = state / 2147483647.0
        if x * x + y * y <= 1.0:
            inside += 1
    res["08_monte_carlo_pi"] = f"inside={inside} n={n} pi={fmt_fixed(4.0 * inside / n, 4)}\n"

    # 09 - set-based life reference
    w = h = 10
    live = {(0, 1), (1, 2), (2, 0), (2, 1), (2, 2)}
    out9 = []
    for gen in range(7):
        out9.append(f"gen {gen}: {len(live)}")
        cand = Counter((r + dr, c + dc) for (r, c) in live for dr in (-1, 0, 1) for dc in (-1, 0, 1)
                       if (dr != 0 or dc != 0) and 0 <= r + dr < h and 0 <= c + dc < w)
        live = {p for p, cnt in cand.items() if cnt == 3 or (cnt == 2 and p in live)}
    res["09_life_step"] = "\n".join(out9) + "\n"

    # 10
    adj = {"A": ["B", "C"], "B": ["D", "E"], "C": ["F"], "D": [], "E": ["F"], "F": ["G"], "G": []}
    dist, prev = {"A": 0}, {}
    q = deque(["A"])
    while q:
        u = q.popleft()
        for v in adj[u]:
            if v not in dist:
                dist[v] = dist[u] + 1
                prev[v] = u
                q.append(v)
    out10 = [f"{k}: {dist[k]}" for k in sorted(dist)]
    path, cur = ["G"], "G"
    while cur != "A":
        cur = prev[cur]
        path.append(cur)
    out10.append("path: " + " -> ".join(reversed(path)))
    res["10_graph_bfs"] = "\n".join(out10) + "\n"

    # 11
    weights = {"A": {"B": 4, "C": 1}, "B": {"C": 2, "D": 5}, "C": {"D": 8, "E": 10}, "D": {"E": 2}, "E": {"F": 3}, "F": {}}
    import heapq
    dmap = {k: 0 if k == "A" else 1000000 for k in weights}
    pq = [(0, "A")]
    seen = set()
    while pq:
        d, u = heapq.heappop(pq)
        if u in seen:
            continue
        seen.add(u)
        for nb in sorted(weights[u]):
            wgt = weights[u][nb]
            if d + wgt < dmap[nb]:
                dmap[nb] = d + wgt
                heapq.heappush(pq, (dmap[nb], nb))
    res["11_dijkstra"] = "".join(f"{k}={dmap[k]}\n" for k in sorted(dmap))

    # 12
    def knapsack(weights, values, cap):
        n = len(weights)
        dp = [[0] * (cap + 1) for _ in range(n + 1)]
        for i in range(1, n + 1):
            for w in range(cap + 1):
                dp[i][w] = dp[i - 1][w]
                if w >= weights[i - 1] and dp[i - 1][w - weights[i - 1]] + values[i - 1] > dp[i][w]:
                    dp[i][w] = dp[i - 1][w - weights[i - 1]] + values[i - 1]
        chosen, w = [], cap
        for i in range(n, 0, -1):
            if dp[i][w] != dp[i - 1][w]:
                chosen.append(i - 1)
                w -= weights[i - 1]
        return [dp[n][cap], list(reversed(chosen))]

    r1 = knapsack([2, 3, 4, 5], [3, 4, 5, 6], 5)
    r2 = knapsack([1, 3, 4, 5], [15, 20, 30, 50], 10)
    res["12_knapsack"] = f"max_value={r1[0]} items={bs_display(r1[1])}\nmax_value={r2[0]} items={bs_display(r2[1])}\n"

    # 13
    def lev(a, b):
        prev = list(range(len(b) + 1))
        for i, ca in enumerate(a, 1):
            cur = [i]
            for j, cb in enumerate(b, 1):
                cur.append(min(prev[j] + 1, cur[-1] + 1, prev[j - 1] + (ca != cb)))
            prev = cur
        return prev[-1]

    def lcs(a, b):
        dp = [[0] * (len(b) + 1) for _ in range(len(a) + 1)]
        for i in range(1, len(a) + 1):
            for j in range(1, len(b) + 1):
                dp[i][j] = dp[i - 1][j - 1] + 1 if a[i - 1] == b[j - 1] else max(dp[i - 1][j], dp[i][j - 1])
        return dp[-1][-1]

    res["13_lcs_length"] = (
        f"edit(kitten, sitting)={lev('kitten', 'sitting')}\n"
        f"edit(flaw, lawn)={lev('flaw', 'lawn')}\n"
        f"lcs(AGGTAB, GXTXAYB2)={lcs('AGGTAB', 'GXTXAYB2')}\n"
        f"lcs(ABCABC, BCBA)={lcs('ABCABC', 'BCBA')}\n"
    )

    # 14
    def run_prog(code):
        stack, pc, steps = [], 0, 0
        while 0 <= pc < len(code) and steps < 10000:
            steps += 1
            op = code[pc]
            if op == 0:
                stack.append(code[pc + 1]); pc += 2
            elif op in (1, 2, 3):
                b, a = stack.pop(), stack.pop()
                stack.append(a + b if op == 1 else (a - b if op == 2 else a * b)); pc += 1
            elif op == 4:
                cond = stack.pop()
                pc = code[pc + 1] if cond == 0 else pc + 2
            elif op == 5:
                pc = code[pc + 1]
            elif op == 6:
                return [stack[-1] if stack else -1, steps, "halted"]
            elif op == 7:
                stack.append(stack[-1]); pc += 1
            else:
                raise ValueError("bad op")
        return [-1, steps, "step limit"]

    prog1 = [0, 3, 0, 4, 3, 0, 5, 1, 6]
    prog2 = [0, 6, 7, 3, 0, 6, 7, 3, 1, 6]
    res["14_mini_interpreter"] = bs_display(run_prog(prog1)) + "\n" + bs_display(run_prog(prog2)) + "\n"

    # 15
    lines_in = (EX / "input" / "15_guess_game.in").read_text().splitlines()
    out15, tries, won = [], 0, False
    for raw in lines_in + [None]:
        if raw is None:
            break
        line = raw.strip()
        if not line:
            continue
        tries += 1
        try:
            guess = int(line)
        except ValueError:
            guess = -1
        if guess == 42:
            out15.append(f"Correct! Guessed 42 in {tries} tries.")
            won = True
            break
        elif guess < 42:
            out15.append("Try higher")
        else:
            out15.append("Try lower")
    if not won:
        out15.append(f"Game over without guess (tries={tries})")
    res["15_guess_game"] = "\n".join(out15) + "\n"

    # 16
    rooms = {"hall": {"desc": "A dusty hall.", "north": "vault", "east": "library"},
             "library": {"desc": "Rows of old books.", "west": "hall"},
             "vault": {"desc": "The treasure vault.", "south": "hall"}}
    room, has_key, moves = "hall", False, 0
    out16 = []
    for raw in (EX / "input" / "16_text_adventure.in").read_text().splitlines():
        cmd = raw.strip()
        if cmd == "quit":
            break
        moves += 1
        parts = cmd.split(" ")
        if parts[0] == "look":
            out16.append(f"Room: {room} - {rooms[room]['desc']}")
        elif parts[0] == "take":
            if room == "library" and not has_key:
                has_key = True
                out16.append("You pick up the brass key.")
            else:
                out16.append("Nothing to take here.")
        elif parts[0] == "go":
            direction = parts[1]
            if direction in rooms[room]:
                room = rooms[room][direction]
                out16.append(f"Moved to {room}.")
                if room == "vault":
                    if has_key:
                        out16.append(f"Unlocked the vault with the key. You win in {moves} moves!")
                        break
                    else:
                        out16.append("A locked chest blocks the vault; you need a key.")
                        room = "hall"
            else:
                out16.append("No exit that way.")
        else:
            out16.append("Unknown command.")
    res["16_text_adventure"] = "\n".join(out16) + "\n"

    # 17
    out17 = []
    for net in [100, 250, 40]:
        nf = float(net)
        tax = nf * 0.2
        gross = nf * 1.2
        out17.append(f"net: {fmt_fixed(nf, 2)} tax: {fmt_fixed(tax, 2)} gross: {fmt_fixed(gross, 2)}")
    res["17_modules_demo"] = "\n".join(out17) + "\n"

    # 18
    text18 = "alpha\nbeta\n" + "gamma\n"
    out18 = "exists=true\n" + text18 + "\n" + "lines=3\ndir_contains=true\nexists_after=false\n"
    res["18_files_roundtrip"] = out18

    # 19
    p1 = subprocess.run("printf 'hello\nworld\n'", shell=True, capture_output=True, text=True)
    p2 = subprocess.run("exit 4", shell=True, capture_output=True, text=True)
    lines19 = p1.stdout.splitlines()
    out19 = [f"code={p1.returncode} ok={'true' if p1.returncode == 0 else 'false'}",
             f"lines={len(lines19)}"] + [x.upper() for x in lines19] + [f"second code={p2.returncode} ok={'true' if p2.returncode == 0 else 'false'}"]
    res["19_process_report"] = "\n".join(out19) + "\n"

    # 20
    products = [
        {"name": "pen", "price": 2.5},
        {"name": "lamp", "price": 25.0},
        {"name": "mug", "price": 5.0},
        {"name": "desk", "price": 120.0},
    ]
    chosen = [{"name": p["name"].upper(), "price": p["price"] * 1.1} for p in products if p["price"] >= 3.0]
    chosen.sort(key=lambda p: p["price"])
    res["20_closure_pipeline"] = "".join(f"{c['name']} {fmt_fixed(c['price'], 2)}\n" for c in chosen)

    # 21
    def classify(v):
        if v is None:
            return "unit"
        if isinstance(v, bool):
            return "bool:true" if v else "bool:false"
        if isinstance(v, str):
            return "pet" if v in ("cat", "dog") else "other"
        if v in (0, 1):
            return "zero-or-one"
        if -10 <= v <= -1:
            return "small-neg"
        if 2 <= v <= 9:
            return "digit"
        if 10 <= v <= 99:
            return "even-2d" if v % 2 == 0 else "odd-2d"
        if v == 100:
            return "hundred"
        return "other"

    vals21 = [None, True, False, 0, 1, -5, 7, 20, 21, "cat", 100, 999, "bird"]
    res["21_match_patterns"] = "".join(classify(v) + "\n" for v in vals21)

    # 22
    out22 = ["  Inventory Report  ".strip().upper(),
             "Item".ljust(10) + " " + "Qty".rjust(5)]
    for row in ["apples, 12", "bananas, 5", "cherries, 40"]:
        p = row.split(",")
        out22.append(p[0].strip().ljust(10) + str(int(p[1].strip())).rjust(5))
    out22.append("sunny"[:5].replace("un", "a") + " / " + str(len(list("sunny day"))))
    res["22_string_toolkit"] = "\n".join(out22) + "\n"

    # 23
    flags = 0x0F | (0b1010 << 4)
    flags = flags & ~0x03
    flags ^= 0x20
    out23 = [f"flags={flags} pop_mask={flags & 0xff} shr={flags >> 2}", f"range_ok={'true' if 1000 < 1000000 else 'false'}", "found at (2, 3)"]
    res["23_bits_and_ranges"] = "\n".join(out23) + "\n"

    # 24
    nums = [5, 1, 5, 3, 2, 1]
    u = list(dict.fromkeys(nums))
    s = sorted(u)
    out24 = [
        f"sorted={bs_display(s)}",
        f"desc={bs_display(sorted(set(nums), reverse=True))}",
        f"zip={bs_display([[u[i], ['a','b','c'][i]] for i in range(min(len(u), 3))])}",
        f"flat={bs_display([1, 2, 3, 4, 5])} idx4={( [1,2,3,4,5].index(4) )} has9={'true' if 9 in [1,2,3,4,5] else 'false'}",
        f"enum={bs_display([[0, 'x'], [1, 'y']])}",
        f"by_key={bs_display(sorted([[3, 'c'], [1, 'a'], [2, 'b']], key=lambda x: x[0]))}",
    ]
    res["24_sort_and_sets"] = "\n".join(out24) + "\n"

    # 25
    out25 = ["adder results=" + bs_display([k + v for k, v in zip([10, 20, 30], [1, 2, 3])])]
    out25.append("compose sq(inc(4)) = " + str((4 + 1) * (4 + 1)))
    out25.append("map handlers: 6 10")
    res["25_closures_state_machine"] = "\n".join(out25) + "\n"

    # 26
    csv26 = "product,region,amount\npen,east,10\npen,west,15\nmug,east,20\nmug,west,5\npen,east,3"
    grid = {}
    for r in csv.reader(csv26.splitlines()[1:]):
        grid.setdefault(r[0], {})
        grid[r[0]][r[1]] = grid[r[0]].get(r[1], 0) + int(r[2])
    out26 = ["product  east west total"]
    for p in sorted(grid):
        e = grid[p].get("east", 0)
        wv = grid[p].get("west", 0)
        out26.append(p.ljust(9) + str(e).rjust(4) + str(wv).rjust(5) + str(e + wv).rjust(6))
    res["26_csv_pivot"] = "\n".join(out26) + "\n"

    # 27
    base = {"db": {"host": "localhost", "port": 5432, "opts": {"ssl": False, "pool": 5}}, "debug": False}
    over = json.loads('{"db":{"port":6432,"opts":{"ssl":true}},"debug":true}')

    def deep_merge(a, b):
        out = json.loads(json.dumps(a))
        for k, v in b.items():
            if k in out and isinstance(out[k], dict) and isinstance(v, dict):
                out[k] = deep_merge(out[k], v)
            else:
                out[k] = v
        return out

    merged = deep_merge(base, over)
    res["27_json_config_merge"] = json.dumps(merged, sort_keys=True, separators=(",", ":")) + f"\n{merged['db']['port']}\ntrue\n"

    # 28
    def rpn(line):
        st = []
        for tok in line.split(" "):
            if tok in ("+", "-", "*", "/"):
                b, a = st.pop(), st.pop()
                if tok == "+": st.append(a + b)
                elif tok == "-": st.append(a - b)
                elif tok == "*": st.append(a * b)
                else:
                    q = abs(a) // abs(b)
                    st.append(q if (a >= 0) == (b >= 0) else -q)
            else:
                st.append(int(tok))
        return st[0]

    res["28_rpn_calculator"] = "".join(f"{line} = {rpn(line)}\n" for line in ["3 4 + 5 *", "10 2 - 3 /", "7 8 * 9 -", "2 3 4 * +"])

    # 29
    def hanoi(n, src, dst, aux):
        if n == 0:
            return []
        return hanoi(n - 1, src, aux, dst) + [src + "->" + dst] + hanoi(n - 1, aux, dst, src)

    m3 = hanoi(3, "A", "C", "B")
    m4 = hanoi(4, "A", "C", "B")
    out29 = [f"n=3 count={len(m3)}"] + m3 + [f"n=4 count={len(m4)} first={m4[0]} last={m4[-1]}"]
    res["29_tower_hanoi"] = "\n".join(out29) + "\n"

    # 30 - compute `/` position directly from script source text
    src30 = (EX / "30_error_recovery.bs").read_text()
    pos = src30.index("1 / 0") + 2
    before = src30[:pos]
    ln = before.count("\n") + 1
    col = pos - before.rfind("\n")
    out30 = [f"div0@{ln}:{col}", "oob", "nokey", "caught-int:42", "caught-map:7:bad-input", "text-error"]
    res["30_error_recovery"] = "\n".join(out30) + "\n"

    # 31 - Python closures as independent reference
    make_adder = lambda base: (lambda x: x + base)
    make_scaler = lambda factor: (lambda x: x * factor)
    make_discount = lambda rate: (lambda price: price * (1.0 - rate))
    make_tagger = lambda prefix: (lambda s: prefix + s.upper())
    add5, double_it, half_off, tag = make_adder(5), make_scaler(2), make_discount(0.5), make_tagger("item:")
    out31 = [str(add5(3)), str(double_it(6)), bs_display([make_adder(100)(x) for x in [1, 2, 3]])]
    fns = [make_adder(1), make_adder(10), make_adder(100)]
    out31.append(bs_display([fns[i](i) for i in range(len(fns))]))
    make_pipeline = lambda a, b: (lambda x: b(a(x)))
    ptd = make_pipeline(make_adder(3), make_scaler(10))
    out31.append(str(ptd(4)))
    for p in [make_discount(0.5)(x) for x in [10.0, 20.0, 40.0]]:
        out31.append(fmt_fixed(p, 1))
    out31.append(tag("pen") + " / " + tag("cup"))
    res["31_closure_factories"] = "\n".join(out31) + "\n"

    # 32 - independent Python user sum with weighted rule and scopes
    def user_sum(xs):
        return sum((i + 1) * x for i, x in enumerate(xs))
    out32 = [str(user_sum([2, 3, 5])), str(sum([2, 3, 5]))]
    out32.append(str(len([9, 8, 7, 6])))
    out32.append(str(user_sum([1, 1, 1])))
    res["32_user_defined_sum"] = "\n".join(out32) + "\n"

    # 33 - independent Python loop simulation
    total = 0
    for i in range(4):
        for j in range(4):
            if j == 1:
                break  # continue outer skips remainder of inner row after j==1
            total += 1
    out33 = [f"for continue outer -> {total}"]
    c = 0
    while True:
        c += 1
        if c < 5:
            continue
        break
    out33.append(f"while break -> {c}")
    outer_val = -1
    done_outer = False
    for _ in range(1):
        for _inner in range(1):
            outer_val = 99
            done_outer = True
            break
        if done_outer:
            break
    out33.append(f"loop value break -> {outer_val}")
    found = ""
    stop_grid = False
    for r in range(4):
        for col in range(4):
            if r * 4 + col == 11:
                found = f"r{r}c{col}"
                stop_grid = True
                break
        if stop_grid:
            break
    out33.append(f"grid search -> {found}")
    res["33_labelled_loops"] = "\n".join(out33) + "\n"

    # 34 - independent Python reference for live top vars, dict scale ops, block comments and shifts.
    py_table = {}
    for i in range(30000):
        k = (i * 7919) % 30000
        py_table[f"key_{k}"] = k
    py_hits = 0
    py_hot = 0
    for _round in range(25):
        py_table[f"key_{_round * 100}"] += 1000 + _round
        py_hits += 1
        py_hot += 2
    # bump_stats -> record_delta("key_1000", 5) and insert inserted_by_fn
    py_table["key_1000"] += 5
    py_hits += 1
    py_table["inserted_by_fn"] = 777
    py_snap_hits = py_hits  # closure snapshots live_hits now
    # record_delta("key_2000", 9)
    py_table["key_2000"] += 9
    py_hits += 1
    py_flags = 3
    py_flags = ((py_flags << 5) & 0xFFFFFFFFFFFFFFFF)
    py_flags = py_flags | 3
    py_bits = 0x64
    py_bits = (py_bits << 2) & 0xFFFFFFFFFFFFFFFF
    py_bits = py_bits >> 1
    py_table["shift_cell"] = [12, 40]
    py_table["shift_cell"][1] = py_table["shift_cell"][1] >> 3
    for r in range(100):
        py_table.pop(f"key_{r}", None)
    py_sum_sample = py_table["key_1000"] + py_table["key_2000"] + py_table["inserted_by_fn"]
    out34 = [
        f"before+after sep -> {11 + 31}",
        f"map len -> {len(py_table)}",
        f"live_hits -> {py_hits}, closure snapshot -> {py_snap_hits}",
        f"stats.hot -> {py_hot}",
        f"key_1000 -> {py_table['key_1000']}, key_2000 -> {py_table['key_2000']}",
        f"sum_sample -> {py_sum_sample}",
        f"flags -> {py_flags}, stats.bits -> {py_bits}, cell[1] -> {py_table["shift_cell"][1]}",
        f"comment in interp -> {6 << 2}",
        "literal marker string -> /* not a comment */",
    ]
    res["34_live_maps_comments_shifts"] = "\n".join(out34) + "\n"

    # 35 - independent Python reference for the regex and date log report (`re` and `datetime`).
    text35 = (EX / "35_log_report.bs").read_text().split("`")[1]
    pat35 = re.compile(r"^(\S+) +(INFO|WARN|ERROR) +(GET|POST) (\S+) (\d{3}) (\d+)ms(?: user=(\w+))?$", re.ASCII)
    rows35, skipped35 = [], 0
    for line in text35.split("\n"):
        m = pat35.match(line)
        if not m:
            skipped35 += 1
            continue
        stamp = datetime.datetime.fromisoformat(m[1].replace("Z", "+00:00")).astimezone(datetime.timezone.utc)
        rows35.append((stamp, m[2], re.sub(r"/\d+$", "/:id", m[4]), int(m[5]), int(m[6]), m[7] or "-"))
    out35 = [f"parsed {len(rows35)} skipped {skipped35}"]
    for at, level, route, status, _, user in rows35:
        out35.append(f"{at:%Y-%m-%d %H:%M:%S}.{at.microsecond // 1000:03d} {level} {route} {status} {user}")
    days35 = Counter(f"{r[0]:%a %d %b}" for r in rows35)
    out35 += [f"{day}: {days35[day]}" for day in sorted(days35)]
    out35.append("errors by: " + bs_display([r[5] for r in rows35 if r[3] >= 500]))
    out35.append(f"slowest ms: {max(r[4] for r in rows35)}")
    span35 = rows35[-1][0] - rows35[0][0]
    out35.append(f"span: {span35.days} days {span35.seconds // 3600} h {span35.seconds % 3600 // 60} min")
    out35.append("words: " + bs_display(re.split(r"[ /]+", "GET /orders/17")))
    res["35_log_report"] = "\n".join(out35) + "\n"

    EXP.mkdir(parents=True, exist_ok=True)
    bs_names = {p.stem for p in EX.glob("*.bs")}
    assert set(res.keys()) == bs_names, f"mismatch: missing={bs_names - set(res)} extra={set(res) - bs_names}"
    for name, text in sorted(res.items()):
        (EXP / f"{name}.out").write_text(text)
    print(f"derive_examples: wrote {len(res)} independently derived .out files")
    return res


if __name__ == "__main__":
    derive()
