# bloodscript: plan

An embeddable, sandboxed, dynamically typed scripting language for Blood programs, in the spirit of
Rhai: easy to embed, safe on untrusted scripts, familiar to someone who writes the host language.
Target: Blood 0.0.25, pure Blood, `caps: []`, no FFI.

## Why, given `pkg/lua` and `bloodscm`

`pkg/lua` already gives Blood a sandboxed script VM. bloodscript is worth building only for what it lacks:

- Blood-flavoured syntax, real `i64` integers (Lua 5.1 has only `f64`), and no `nil`-on-typo surprises.
- Host functions registered on the engine with mutable access to host state, not one string-dispatched `Host.call`.
- Value semantics: no aliasing between script values and no garbage collector.
- Script errors with line and column.

## What it looks like

```
fn discount(order) {
    if order.total > 100 { 0.1 } else { 0.0 }
}

let order = #{ id: 7, total: 0, lines: [40, 75] }
for n in order.lines { order.total += n }

let big = order.lines.filter({ x => x > 50 })
try {
    charge(order.id, order.total)        // host function
} catch (e) {
    log("order ${order.id} failed: $e")
}
discount(order)                          // last expression is the result
```

Host side:

```blood
let e = Engine.create<App>()
e.register("charge", 2, charge)          // fn charge(mut app: App, mut c: Call)
let script = e.compile(src)?             // unknown functions are refused here
let v = e.run(script, mut app)?
```

## Language, v1

| Area | Decision |
|---|---|
| Types | unit, bool, `i64`, `f64`, string, array, object map, function, host handle |
| Syntax | Blood-like: newline-terminated, `"$x ${e}"`, `{ x => ... }` closures, `#{ }` maps |
| Statements | `let`, `const`, `fn`, `if`, `while`, `loop`, `for in`, `match` on literals, `break`, `continue`, `return`, `throw`, `try/catch` |
| Assignment | copies. `let b = a` then changing `b` leaves `a` alone |
| Closures | capture **by value** when created |
| Methods | `x.f(y)` is `f(x, y)`, with `x` passed by reference so `push` can change it |
| Arithmetic | checked; overflow and division by zero are catchable script errors, never a Blood trap |
| Not in v1 | classes, coroutines, `eval`, script modules, custom operators, bigint |

Capture by value differs from Rhai, which turns captured variables into shared ones. It is what makes
reference cycles impossible, and so what lets us have no GC. A closure cannot be used as a mutable counter.

## Architecture

    source -> lexer -> parser (AST with spans) -> compiler (slots, native ids) -> bytecode -> VM

- **Bytecode stack VM** with its own frame stack. Script recursion never uses the host stack, which
  Blood does not protect with tail calls.
- **Locals are resolved to slots** and natives to an index at compile time; no name lookup at run time.
- **Moves on last use:** `MoveLocal` moves a local slot instead of cloning it when the compiler proves
  last use (implemented for variables read once in non-loop top-level statements of a function or script,
  outside enclosing loops). Loop bodies never move out a reused slot. Slot-direct ops (`ArrLenSlot`,
  `SlotIndexGet`) also avoid whole-array clones in `for x in array` iteration.
- **The VM is resumable:** its core returns `Done(value)` or `HostCall(name, args)`. One interpreter
  then serves both kinds of host function below.
- **Limits:** steps, call depth, memory, string and array size, parser nesting. Exceeding one ends
  the script and cannot be caught by it.

| File | Holds |
|---|---|
| `src/value.blood` | `Val`, conversions, equality, display |
| `src/lexer.blood`, `src/ast.blood`, `src/parser.blood` | front end |
| `src/compile.blood`, `src/op.blood` | slots, captures, bytecode |
| `src/vm.blood`, `src/limits.blood` | execution and budgets |
| `src/engine.blood` | public API, registration |
| `src/lib_*.blood` | built-in string, array, map and math functions |
| `cli/` | separate workspace member: run a file, `-e`, REPL. The library stays `caps: []` |

## Embedding: what Blood allows

Rhai's API rests on storing capturing closures and on trait objects. Blood has neither, so the API had
to differ. `spikes/embedding` holds the probes; all 6 tests pass on 0.0.25.

| Probe | Result | Used for |
|---|---|---|
| Stored `fn(mut C, mut Call)` | works | **Main API.** Host state travels in `C` instead of being captured |
| Same, returning `Result` | refused: the result is assumed to borrow from the arguments | so natives write `c.ret` / `c.err` |
| `service Host` | works | **Second API**, for host functions that do I/O: a stored `fn` cannot have `needs` |
| Capturing closure passed down each call | works | not used; would fix one closure per run |
| Trait-based argument conversion | works | typed argument helpers |
| Engine generic over a host value type | works | not used; it makes every type generic |
| Nested in-place store in owned values | works by take, edit, put back | `a.b[2] = x` without copying the containers |

Consequences:

- Rhai's `register_fn("add", |a: i64, b: i64| a + b)` is **not possible**. A native reads its own arguments:
  `let .Some(n) = c.int(0) else { return }`, where `c.int` records the type error.
- Host objects stay in `C`; scripts hold a `Handle { kind, id }`.
- In v1 a native cannot call back into a script. `map`, `filter` and `sort` are therefore implemented
  by the VM, not as natives.

## Milestones

Each ends with `blood check`, `blood lint` and `blood test` clean.

1. **Walking skeleton.** Integers, strings, `let`, `if`, `while`, `fn`, calls, one registered native,
   step limit, CLI running a file. Proves the whole path, including the resumable VM.
2. **Values.** Floats, arrays, maps, nested assignment, `for`, interpolation, methods by reference.
   Benchmark here: if copying dominates, add move-on-last-use now rather than later.
3. **Control and errors.** Closures, `match`, `throw`/`try`, spans in every error, stack traces.
4. **Embedding.** `Host` service, handles, argument helpers, calling a script function from the host,
   reusing a compiled script, persistent scope.
5. **Hardening.** All limits; fuzz the lexer, parser and compiler (`blood test --fuzz`) with the rule
   that no input may trap; hostile scripts for memory and time.
6. **Library and docs.** Built-ins, REPL, golden example programs as in `bloodscm`, a guide, and
   benchmarks against `pkg/lua`.

Later: optional optimiser passes and `lsp` (script modules are delivered in milestone 6).

## Risks

- **Copy cost** was measured in milestone 2 and dominated array iteration and handoffs before
  `MoveLocal` and slot-direct `for` ops (see Benchmarks: ~50x and ~2.3x improvements). Copy-on-write
  remains a fallback if shared array reuse still dominates.
- **Traps:** a Blood trap in the interpreter kills the host. All script arithmetic, indexing and
  string slicing must use checked forms; the fuzzing in milestone 5 checks this.
- **Map keys from untrusted input:** resolved with a hash-free balanced B+ tree (`ScriptMap`, originally a
  sorted `Vec<MapField>` in milestone 2; no hashing at all so hash flooding is impossible).
- **Blood is pre-1.0** and breaks compatibility. Pin `toolchain: "0.0.25"`.

## Decisions made

1. Syntax is Blood-like, not Rhai-compatible.
2. Closures and nested `fn`s capture by value at creation; there is no garbage collector. (Round 9 item 1:
   top-level `fn`s read/write top-level `let` variables live; see Round 9 item 1 decision update below.)
3. Milestone 2 numeric rules (`f64` alongside `i64`):
   - Literals: digits with a fractional part (`1.5`, `0.25`) or exponent (`1e3`, `2.5e-1`). A `.` must be
     followed by a digit to belong to a float, so `0..n` stays an integer range start. Unparseable or
     out-of-range float literals fail with a positioned script error.
   - Int/float mixing in `+ - * / %` and `< <= > >=`: allowed, promoting the `i64` operand to `f64`
     (integers above 2^53 lose precision when promoted in a mixed expression). Two `i64` operands always
     stay integer for arithmetic and exact `i64` comparison.
   - Division and remainder: `i64 / i64` is truncating checked integer division and `i64 % i64` is checked
     integer remainder (`division by zero` and `MIN / -1` are script errors). Division or remainder with
     any `f64` operand is IEEE-754 floating point: `x / 0.0` gives `±inf`, `0.0 / 0.0` gives `NaN`, and
     float `% 0.0` gives `NaN` without trapping. Float overflow to infinity is IEEE `inf`, not an error.
     Integer overflow and integer `MIN % -1` remain script errors.
   - NaN and comparisons: `< <= > >=` with a `NaN` operand are all `false` (IEEE). Mixed `i64`/`f64` orderings
     and `==`/`!=` compare exact mathematical values without rounding the integer at 2^53 (`compare_int_f64`
     compares against `trunc(f)` and the exact integer part of `f`, guarding `±2^63` bounds). `1 == 1.0` is
     `true` and `1 != 1.0` is `false`. `Float` equality with a non-number uses IEEE `==` so `NaN` is unequal
     to everything including itself; containers use this same equality element-wise.
   - Float to int conversion (`to_int(x)` free function, and `x.to_int()` method) truncates toward zero for
     finite floats inside `[i64::MIN, 2^63)`. On `NaN`, `±inf` or a float outside i64 range it is a **script
     error** (`to_int on NaN or infinity` / `to_int out of i64 range`), never `0` or a clamped value, and
     never traps. `to_float` converts `i64` to `f64` and passes `f64` through.
4. Maps, places and value depth (milestone 2):
   - Map representation (updated round 10 item 1, superseding round-9 struct/free-list layout): `ScriptMap`
     is a `pub enum` in `Val.Obj(ScriptMap)` with two hash-free forms: `Small` (`0..32` entries in one sorted
     `Vec<MapField>`, **zero** allocation when empty, no tree arena) and `Tree` (above 32 entries, a **hash-free
     B+ tree**, leaf capacity 32, `Vec<BNode>` arena with node-index links and **no free-list slots** — removed
     nodes are merged/borrowed then compacted out of the arena once per `remove`, so clone is compact and
     removed nodes are released). Ascending-edge leaf splits use left 28 / right 5 (non-root sequential
     leaves >= 28/32 = 87% full, measured min 28 avg 87% at 10,000 keys); internal occupancy bounds keep
     `O(log n)` height. Search, insert, `m[k] = v`, `m[k] += 1` and remove take `O(log n)` comparisons and
     bounded shifts (`<= 32` entries per leaf). It uses **no hashing**, so hash flooding is impossible and
     keys iterate in sorted order. `val_mem` of a map is an exact cached byte count (`map_val_mem` is `O(1)`
     on `Tree` and small bounded sum on `Small`) covering node/item `Vec` buffer lengths, separator and
     entry string heap (`0` for <= 23-byte SSO strings, `len + 40` above) and `val_mem` of entry values.
     Cached `bytes` depends on `len` and contents (never `Vec.cap()`), so structural `.clone()` preserves it
     exactly and `map_invariants_ok` audits `bytes` against full recomputation. Embedder API and
     `Call.script_map` are documented in `docs/embedding.md`; historical benchmark numbers below stay as records.
   - Indexing: `a[i]` on arrays requires an `i64` index in `0..a.len()`, else `index out of range` at the
     `[` span. `m.key` and `m["key"]` read map fields; a missing key is a `missing key '...'` script error
     at the field/index span. Indexing non-containers is a positioned script error.
   - Assignment to a place (`x`, `m.f`, `a[i]`, chains like `a.b[2].c`) mutates in place with
     `std.mem.replace` take-edit-put-back on each container along the path, moving `Vec` handles instead of
     cloning containers. Plain `=` and compound `+= -= *= /= %=` evaluate dynamic index expressions once,
     left-to-right, before the right-hand side. `=` on an existing field/index updates it; plain `=` to a missing map key at the **last** place step
     (`m.x = 1`, `m["x"] = 1`) inserts the key. Assigning to an out-of-range array index, reading a missing
     key, `m.missing += 1` on a missing key or any **missing intermediate** place step (`m.a.b = 1` when `a`
     is absent) remains a positioned script error. Reading a field, index, or variable yields a value copy;
     `let`, assignment and call arguments copy containers.
   - Value nesting depth is capped by `max_value_depth` (default 64, hard ceiling 512). Script array and map
     literals and stores check depth before constructing; native return values are checked at the VM
     boundary (`Vm.run` on host resume). `val_eq` and `val_display` are depth-bounded, and Blood's own `clone` and
     drop of recursive enums are stackless.

5. Methods and built-ins (milestone 2):
   - `x.f(y)` is `f(x, y)`. For VM built-ins, when `x` is a place (`var`, `m.field`, `a[i]` and chains),
     the receiver is mutated in place in the frame slot via path take/edit/put-back (`place_take` and
     `place_store` moving `Vec` handles, not deep-copying containers). Non-place receivers (literals,
     arithmetic results, function call results) are passed by value and mutations on them are discarded.
     Free function form `f(x, y)` behaves the same (`push(a, 1)` mutates `a` if `a` is a place).
     For a script function or registered native with matching name and arity `argc + 1`, `x.f(y)` is
     syntactic sugar for `f(x, y)` (native `Call` args remain by-value copies). Unknown methods and
     wrong method arity are compile errors at the method name span. Rule for name collisions (updated round 7):
     a user `fn` (top-level or nested), local function variable or registered native shadows a built-in
     or higher-order name on FREE calls in its scope (`sum(xs)` calls user `sum`); method calls `x.sum()`
     still use the built-in/HOF method for receivers that have one. No compile error is raised for `fn`
     names that match built-ins.
   - Built-ins now (`x` is receiver, total arg counts include `x`): `len(x)` (`str` character length, array or
     map length), `push(x, v)` (appends to array or appends string to string; returns unit), `pop(x)`
     (removes and returns last array element; `pop on empty array` is a positioned script error),
     `insert(x, k, v)` (array: insert at `0 <= i <= len` else `insert index out of range`; map: string key
     insert-or-replace), `remove(x, k)` (removes and returns array element at index or map value by string
     key; missing key/index is a positioned script error), `contains(x, k)` (array element equality,
     map key membership or string substring), `keys(m)` and `values(m)` (arrays in sorted key order;
     values deep-copied), `to_string(x)` (top-level `Text` raw, numbers/bools formatted, arrays `[a, b]` and maps
     `#{"k": v}` with strings inside containers quoted and escaped; string limit checked before every append), `type_of(x)` (`unit`, `int`, `float`, `bool`,
     `string`, `array`, `map`, plus `function` for function values), `to_int` and `to_float`. Built-ins check `max_string_len`, `max_value_depth`
     and memory headroom before allocating.
   - Map keys are strings (`insert` with non-string key is a script error; map literals accept identifier
     or quoted string keys, duplicate literal keys are compile errors).
6. Loops and interpolation (milestone 2):
   - `for x in array` iterates a snapshot copy of the array made once before the loop; `x` is a fresh value
     copy per iteration scoped to the loop. `for i in a..b` (exclusive) and `a..=b` (inclusive) evaluate
     `a` and `b` once; non-integer bounds fail with a positioned script error. Inclusive `a..=b` loops step
     with `ForRangeNext` on a back-edge so `9223372036854775805..=i64::MAX` runs its 3 iterations without
     overflow. `loop { ... }` is an expression that runs until `break`; `break value` yields `value` (bare
     `break` yields `()`, `while`/`for` yield `()`) through a per-loop result slot. `break` and `continue`
     apply to the innermost `while`, `for` or `loop` (outside a loop they are compile errors; labelled breaks
     are not supported). `break`/`continue` emit `DropTo(loop_base_stack)` (and `UnwindTry` for any `try`
     handlers opened inside the loop) so the operand stack and handler stack unwind cleanly even inside
     expression blocks (`return` pops the return value and drops the whole frame).
   - Interpolation `"$x ${expr}"`: `$name` interpolates a variable; `${expr}` parses one expression with
     real source line/column spans so syntax, compile and runtime errors inside braces carry exact inner
     positions; `$$` is a literal `$`, and `$` before anything else is a literal `$`. Strings format raw;
     other values use `to_string` formatting. Strings inside displayed containers quote `"`, `\`, control escapes and `$` (`$$` escape) so container display text parses back to an equal `Val`. `max_string_len` is checked before every append.

## Benchmarks (milestone 2)

Run from the repo root (Blood 0.0.25, `bench/` workspace member with pure-Blood `pkg/lua` `v0.0.25`
dependency, `caps: []`):

```sh
blood bench --samples 9 --warmup-ms 60 --min-ms 100
```

`blood bench` compiles with `-O3`. Each benchmark compiles the script / Lua chunk once outside the
timed loop and runs it per iteration. Limits are raised equally in spirit so neither interpreter stops on
its default step budget (`bloodscript` `max_steps` 50M, `max_memory` 128 MiB; Lua `max_steps` 100M,
`max_mem_bytes` 128 MiB). Workload parity (exact matching results for bloodscript and Lua) is asserted in
`bench/bench_tests.blood`, which runs under `blood test`.

Measured medians on this Linux x86-64 host (shared machine; run-to-run p95 variation exists — see numbers):

| Benchmark (workload) | bloodscript median ns/iter | Lua median ns/iter | Ratio bs / Lua |
|---|---|---|---|
| `fib(12)` recursive calls (`f12`) | 96,116 | 88,135 | 1.09x |
| Loop sum 20,000 (`for i in 0..20000` / Lua `0,19999`) | 2,098,140 | 816,670 | 2.57x |
| Array build 3,000 pushes (`for i in 0..3000 { a.push(i) }`) | 619,309 | 1,191,392 | 0.52x (bs faster) |
| Array iteration 1,500 (`for x in a { s += x }` / Lua index loop) | 524,560 | 577,918 | 0.91x (bs faster) |
| Nested stores 10,000 (`a.b[i % 32] += 1` / Lua `t.b[k] + 1`) | 6,150,780 | 4,278,329 | 1.44x |
| Native map lookup batch: 64 lookups in 256-entry map | sorted Vec: 3,039.7 | `SecureMap`: 938.1 | sorted Vec ~3.2x slower |

Full raw output of that run (including p95 and peak RSS):

```text
name                                                 median ns/iter  p95 ns/iter  peak RSS
------------------------------------------------------------------------------------------
bloodscript_bench.bench_bs_array_build_3000                  619309       955172   2.7 MiB
bloodscript_bench.bench_bs_array_iter_1500                   524560       635525   2.8 MiB
bloodscript_bench.bench_bs_fib12                              96116       146208   2.7 MiB
bloodscript_bench.bench_bs_local_handoff_64                 1065995      1127104   2.8 MiB
bloodscript_bench.bench_bs_loop_20k                         2098140      2924930   2.7 MiB
bloodscript_bench.bench_bs_nested_store_10k                 6150780      9644226   2.6 MiB
bloodscript_bench.bench_lua_array_build_3000                1191392      1450513  37.3 MiB
bloodscript_bench.bench_lua_array_iter_1500                  577918       701305  38.3 MiB
bloodscript_bench.bench_lua_fib12                             88135       150892   3.1 MiB
bloodscript_bench.bench_lua_loop_20k                         816670       919151   2.7 MiB
bloodscript_bench.bench_lua_nested_store_10k                4278329      4620840   2.8 MiB
bloodscript_bench.bench_map_secure_map_contains_256           938.1        958.8   2.5 MiB
bloodscript_bench.bench_map_sorted_vec_contains_256          3039.7       3321.6   2.5 MiB
bench: 13 benchmarks (-O3)
```

Fairness notes:
- Fib, loop sum, array build, array iteration and nested stores are like-for-like algorithms on local data
  with no aliasing dependence. Lua numbers are `f64` internally; benchmarks here use exact small integers.
  Peak RSS of Lua runs after larger benchmarks shows ~37 MiB (allocator high-water mark across Lua states),
  whereas bloodscript RSS stays ~2.7 MiB.
- `bench_bs_local_handoff_64` measures bloodscript local value-copy handoffs; it is NOT compared against
  Lua tables because Lua `local b = a` aliases a table by reference rather than copying values.

Map representation benchmark and tradeoff:
- At 256 keys, 64 lookups take 3,039.7 ns in the sorted `Vec<MapField>` binary search (~47.5 ns/lookup)
  versus 938.1 ns in `std.SecureMap` (~14.7 ns/lookup), so sorted-vector lookup is ~3.2x slower here and
  insert is `O(n)` shift versus hash insert. We still chose the sorted vector because (a) hash flooding is
  impossible with no hash function at all, (b) `SecureMap.new()` needs `std.sys.Random` which our `caps: []`
  library cannot use, and a fixed hardcoded SipKey in a public library is vulnerable to offline collision
  crafting, and (c) worst-case `O(log n)` lookup is deterministic. Scripts can also use natives or handles
  in future milestones if host-scale hash maps are needed.

Copying dominance and before/after:
Baseline measurement showed copying dominated before move-on-last-use and slot-direct loop ops:

1. `for x in array` iteration (`compile_for_arr` originally did `LoadLocal` of the whole array twice per
   iteration for `ArrLen` and `IndexGet`) — command:
   `blood bench -k 'iter_1500' --samples 7 --warmup-ms 30 --min-ms 50`
   - Before (whole array cloned per step): median 51,292,108 ns (p95 52,820,635 ns), peak RSS 2.7 MiB.
   - After (slot-direct `ArrLenSlot` and `SlotIndexGet`, zero whole-array clones): median 1,033,301 ns
     (p95 1,326,234 ns) on the identical command — ~49.6x faster (524,560 ns median in the full run above).
     Lua on the same command: 485,176 ns median.

2. 64 chained local array handoffs (`let v_k = v_{k-1}` on a 2,000-element array, each binding read once) —
   command: `blood bench -k 'handoff_64' --samples 7 --warmup-ms 30 --min-ms 50`
   - Before (`LoadLocal` deep-copied each array: 128,000 element copies): median 2,492,422 ns
     (p95 2,533,118 ns), peak RSS 6.4 MiB.
   - After (`MoveLocal` moves the slot handle in O(1), no deep copies): median 1,066,171 ns
     (p95 1,079,271 ns) — ~2.34x faster and peak RSS down from 6.4 MiB to 2.5 MiB.

Array-building loop improvement was also measured with identical `--samples 7 --warmup-ms 50 --min-ms 80`
flags: median dropped from 23,801,753 ns (before removing per-push O(n) `val_mem` root scans, charging local
container deltas instead) to 1,086,334 ns after the first delta pass, and 619,309 ns in the final table run.

Also fixed in the pre-milestone-2 review (Part 1): script runs check a BLAKE3-free FNV registry fingerprint
over all native names and arities in registration order (`native registry mismatch` on mismatch, including
after extra registrations). Re-registering the same native name replaces arity and function in place at
its original index (last registration wins). Non-loop AST recursion is bounded by node heights stored on
every `Expr` and `Stmt` (checked in `add_expr`/`add_stmt` against `max_parse_depth`, hard cap 512), covering
`+` chains, `&&` chains and `else if` chains built in parser loops. Compiler name/slot lookups use
`std.SecureMap` with a `now_ns`-derived key (no OS randomness `needs`).

6. Function values and closures (milestone 3):
   - Syntax: `{ x => body }`, `{ a, b => ... }`, `{ => ... }` with multi-statement bodies (last expression is
     the closure result). A closure captures referenced enclosing local variables **by value at the moment
     `MakeClosure` executes** (`FnValue { name, fn_index, captures }` stored in `Val.Func`). Captures are
     stored in callee frame slots `arity .. arity+n_captures-1` per call frame; each call frame is fresh so
     assigning a captured variable inside a closure mutates only that call frame's slot and never an outer
     variable. Multi-level and nested named function captures are resolved by lexical free-name sets
     pre-computed per function unit. Top-level script `fn` declarations are global named functions sharing
     live top-level `let` slots (updated round 9 item 1, replacing non-capturing global functions);
     nested named `fn` statements bind closure values into local slots and support self and mutual recursion
     (named nested-function calls compile to `CallCode`, passing current frame variable captures without
     capturing sibling function values and so never forming capture cycles).
   - Named script `fn` names used as expressions (`Var` not shadowed by a local) evaluate to function values
     (`MakeFnRef`). Calling `f(1)` where `f` is a local variable, `CallExpr` (`(expr)(1)`, `a[0](1)`) or a
     field fallback emits `CallValue` which checks target is a function and arity at **run time** (catchable
     script error). Direct `foo(...)` to a global script `fn` keeps compile-time arity checking. For
     `x.f(y)`: built-in methods win first; otherwise script `fn`/native method sugar by value; otherwise
     `x.f` is loaded as a map field function value and called with `y` (runtime type/arity check). Method
     span points at the start of `x` for field value calls.
   - Function equality compares `fn_index` and captured values element-wise (`val_eq`); function display is
     `<fn NAME>` (`<fn closure>` for closures, `<fn fnname>` for named). `type_of` returns `"function"`.
     `val_mem` includes captured value memory so captured data counts towards `max_memory`, and capture
     cloning charges steps and memory before allocating.

7. Higher-order methods on VM frames (milestone 3):
   - `map`, `filter`, `reduce`, `each`, `any`, `all`, `find`, `sort`, `sort_by` are VM built-in frames
     (`Frame.hof` state machines stepped one transition per `step_one` turn, each transition charged a VM
     step plus size-proportional clone/compare/shift charges). Callbacks are script function values invoked
     by pushing script VM frames (`push_script_frame`); script recursion and nested higher-order calls
     never recurse on the host stack and count towards `max_call_depth` and `max_memory`.
   - All higher-order methods are pure with respect to the input array (they iterate/move snapshot values
     and return new values): `map` returns mapped array; `filter` (predicate returns bool) filtered array;
     `reduce(init, fn)` calls `fn(acc, x)` returning final accumulator; `each` calls `fn(x)` for side effects
     and returns unit (use host functions for external side effects since captures are per-call values);
     `any`/`all` short-circuit returning bool; `find` returns first matching element or unit if none;
     `sort()` and `sort_by(cmp)` return a new sorted array leaving the input unchanged. `sort` orders mutually
     comparable ints/floats/strings/bools (`NaN` sorted last, mixed numbers exact); `sort_by` calls `cmp(a, b)`
     which must return an integer (`< 0`, `0`, `> 0`). Comparator callback uses insertion-sort VM state:
     outer index increases monotonically to `n` and inner index only decreases to `0`, so even an inconsistent
     comparator terminates within bounded steps without trapping or hanging.

8. `match` expressions (milestone 3):
   - Syntax `match scrut { pat1 | pat2 if guard => body, ... }`. Patterns: int, float, string and bool
     literals (using value equality rules), unit `()`, integer ranges `lo..hi` and `lo..=hi` (only `i64`
     values match ranges), a binding name binding the scrutinee copy into an arm-local variable visible in
     guard and body, and `_`. Multiple `|` alternatives are allowed if they all bind the same variable
     name or none (otherwise compile error). Arm bodies are a single expression or `{ ... }` block; arms
     are separated by newline, `;` or `,`. Scrutinee evaluated exactly once into a hidden slot. `match` is
     an expression yielding the chosen arm's value. If no pattern (with guard) matches, a script error
     `no matching arm in match expression` is raised at the `match` keyword line/column.

9. `throw`, `try/catch` and stack traces (milestone 3):
   - `throw value` is a statement raising any value (`StmtKind.Throw`, `Op.Throw`); `try { ... } catch (e) { ... }`
     is an expression (`ExprKind.TryCatch`, `catch { ... }` without a binding is also allowed). Both blocks
     have normal statement scoping and yield their last expression as the result of `try`.
   - Runtime script errors (overflow, division by zero, bad index, missing key, type errors, wrong runtime
     call arity, `match` failure, `to_int` on NaN/inf/out-of-range, and native `c.err` errors or argument
     helpers setting `c.err`) are **catchable**. The catch binding receives a map
     `#{ "col": c, "line": l, "message": "..." }` (accessed as `e.message`, `e.line`, `e.col`) for runtime
     errors, and arrives **as the thrown value itself** for `throw value`. Uncaught `throw v` fails the run
     with `uncaught throw: <display of v>` at the `throw` keyword span.
   - **Limit errors are never catchable**: step limit, memory limit, call depth limit, string length limit,
     value nesting limit and source length limit carry `ScriptError.limit_error = true` and bypass all
     handlers (`unwind` is not attempted; `try/catch` around `while true {}` still ends in `Failed`).
   - Unwinding is iterative and host-stack safe: `TryHandler { frame_depth, stack_base, catch_ip }` entries
     form a handler stack per VM; an error or throw pops the innermost handler, drops frames above
     `frame_depth` (releasing slot, stack and HOF state memory), pops operand stack values down to
     `stack_base` releasing their `val_mem`, sets the handler frame's `ip = catch_ip` and pushes the payload
     onto the operand stack, which `StoreLocal(catch_slot)` then binds to the catch variable. `break` and
     `continue` out of `try` blocks emit `UnwindTry(n)` to close inner handlers; `return` and normal function
     return prune handlers by `frame_depth`; HOF callback errors unwind through the HOF frame. HOF state
     memory is accounted on every frame drop so memory bytes never leak across repeated throws.
   - Uncaught `ScriptError` and uncatchable limit errors carry `trace: Vec<TraceFrame>` (each with `name`,
     `line`, `col`), innermost first, **bounded to 32 entries** and skipping HOF state-machine frames.
     Entry 0 is the error site `(line, col)` in the innermost script function; outer entries are the call
     instruction positions in caller frames. `ScriptError.display()` formats the error followed by
     `\n  at NAME (line L, col C)` lines; the CLI prints this to stderr via `err.display()`.
   - Host resume protocol: `Vm.run` remains non-failing and resumable. On `VmExit.HostCall` the host either
     calls `vm.resume_host(v, sp)` or `vm.resume_host_err(msg, sp)` (both non-failing setters storing a
     pending `HostReply`) and calls `vm.run` again; host errors then flow through the same catchable path as
     VM runtime errors instead of escaping `Engine.run` uncatchably.

10. Embedding API and milestone 4 decisions:
   - `Host` service is `pub service Host { fn call(name: str, args: [Val]) -> Val fails { ScriptError }; }` in
     namespace `bloodscript` (used as `bloodscript.Host` outside). Pure natives
     use `e.register(name, arity, run, doc?)` and service-backed functions use `e.register_host(name, arity, doc?)`.
     `Script` native registry fingerprint includes `(name, arity, is_service)`; a compiled script called on an
     engine with a different native table fails `native registry mismatch` (unknown/wrong-arity functions fail
     at compile time as before). `Native.run` is `Option<fn>` so service entries carry no dummy function pointer;
     `is_service` distinguishes them at host-call time.
   - `e.run_with_host(script, mut ctx)?` has `needs { bloodscript.Host }` and drives the same resumable VM core:
     `is_service` natives call `Host.call(name, args)` on the provided layer and everything else calls the
     stored `fn(mut C, mut Call)` on `ctx`. `Host.call` errors and `c.err` errors are delivered via
     `vm.resume_host_err(msg, call_sp)` so they are catchable script errors with the native call-site line/col
     (and `message` equal to the host message); limit errors never go through `resume_host_err`. Calling a
     service native under plain `e.run` produces a positioned catchable script error
     `host function 'NAME' requires run_with_host`. Library stays `caps: []`; root `package.blood` declares
     `test_caps: [.Stdio]` so tests can wire `std.sys.Stdio.Null` into a Stdio-needing test layer (never used in `caps`).
   - Handles are `Val.Handle { kind: str, id: u64 }`: equality by `(kind, id)`, display `<kind #id>` (e.g.
     `<File #3>`), `type_of` `"handle"`, `val_mem` `64 + kind.len()`, rejected by arithmetic/place indexing as
     script errors. `HandleTable` keeps tombstone entries indexed by `id - 1` (ids start at 1 and are never
     reused; `free` sets `live = false`) so `alloc`, `is_live` and `free` are O(1). Handle methods use existing
     native method-name sugar (`x.read()` -> registered native `read` with arity `argc + 1`, receiver handle
     passed as arg 0 by value). Handle field/method without a matching native fails positioned script error
     (`LoadPlace` path and `LoadField` path both name the field).
   - `Call` carries `fn_name` (populated by engine drivers; direct `Call` construction without it falls back
     to the old unprefixed messages). Helpers `int`, `float`, `text`, `bool`, `array`, `map` (`Vec<MapField>` sorted snapshot), `script_map` (`ScriptMap`),
     `function` (`FnValue`), `handle`, `handle_id`, `check_handle` (`HandleTable` liveness + kind) and generic
     `arg<T: FromVal>(i, what)` / `set<T: IntoVal>(v)` return `Option` and set `c.err` naming function and
     argument index. `FromVal`/`IntoVal` implemented for `i64`, `f64`, `bool`, `str`, `Val`, `Vec<T>`,
     `Option<T>` (`.None` <-> `()`) and `Map<str, T>` (`std.Map<str, T>`). Generic methods are declared as `Call.arg` and `Call.set` (called `c.arg`, `c.set`).
   - `FromVal`/`IntoVal` symbols: declared in `src/convert.blood` with free wrappers `from_val`/`to_val`.
     `IntoVal` on `Map` uses `Map.entries()` requiring `T: std.Clone` (bound `T: IntoVal + std.Clone`).
   - Host constants use `e.set_const(name, v)` (`map` keys sorted) and compile into `Script.consts` via
     `Op.LoadConst` (embedded values mean editing engine constants never invalidates already-compiled
     scripts; locals shadow constants). `e.registered()` lists user natives (`kind` `"native"`), service fns
     (`"host"`) and constants (`"const"`, arity 0, doc `"constant"`). Duplicate `register` replaces in place.
   - Host-to-script calls `e.call` / `e.call_val` create a fresh empty VM (`Vm.create_empty` + `Vm.start_function` (wrapping `push_script_frame`)), so repeated calls never accumulate memory
     accounting; errors position at line 1, col 1 for argument/lookup failures or native/call spans inside
     the callee. Name lookup picks the last `FnInfo` matching the function name in `script.fns`.
   - Persistent `Scope`: `Scope` accumulates `code`, `places`, `fns` and callable `FnSig`s of previous chunks.
     Chunk compilation runs `compile_full` with `ScopeAppend` (`fn_offset = prior fns.len()`): code starts at
     prior `code.len()` so jumps are absolute without relocation, `fn_arities` and `FnSig.fn_index` use the
     combined `fn_index`, and `MakeClosure`/`CallCode` add `fn_offset` to local `unit` indices. Chunk main
     `FnInfo` sits at `fns[base_fn]` (`Script.entry_fn`). Persistent global `let` names map to fixed slots
     `< global_count` seeded into main `CState.by_name` (`c.is_scope_main`); `let name = ...` on an existing
     name reuses that slot (`StoreLocal`), move-on-last-use is disabled in scope main so slot values survive,
     and `Op.Return` on main frame copies the global prefix to `Vm.out_globals` which `run_scope` writes back
     to `Scope.slots`. `e.call` on a scope chunk script can also call its named functions by name.
   - Per-run limits `e.run_with_limits` and stats `e.run_with_stats` (`RunStats { steps, memory_bytes,
     peak_memory_bytes }`) do not mutate `e.limits`; `Vm.peak_mem_bytes` is high-water memory, refreshed on
     memory and step charges. Pausable runs use `Vm.slice_budget` (`u64::MAX` default) checked in `step_one`
     before each op: reaching the slice budget yields via `StepOut.Yield`/`VmExit.Yield` (`Runner` maps this
     to `RunProgress.Paused`) without touching `max_steps` or raising any catchable error; genuine `max_steps`
     overruns still raise `limit_script_err("step limit exceeded")`. `Runner` drives pure natives inline
     across slices so native calls can interleave with paused computation.
   - Git dependency layout verified for real (fresh GitHub fetch at `9609794`): `blood pkg add github:xmonader/bloodscript --branch main`
     writes `Dep { name: "bloodscript", source: .Git { url: "https://github.com/xmonader/bloodscript.git", branch: "main" } }`
     and after `blood pkg lock` passes `blood check` and `blood test` in an external package (`caps: []` for the
     dep). Bare `blood pkg add github:xmonader/bloodscript` without `--branch`/`--tag`/`--rev` is refused by `blood pkg` (`requires a revision selector`). Root `package.blood` has `src: "src"` so workspace membership of `cli`, `examples/embed`, etc. does
     not pull examples or CLI into consumers. Doc code blocks in `docs/embedding.md` are verified verbatim by
     extracting every `blood` block into standalone package files and running `blood check` and `blood test`.

11. Container memory byte cache and step-cost rules (round-4 Part 1):
   - Design choice (map payload `Val.Obj` later updated to `ScriptMap` B+ tree in round 9 item 2): keep `Val` variants unchanged at that round so the public
     host API is untouched, and cache each value's exact `val_mem` **inside the VM frame** in parallel arrays
     `Frame.slot_bytes` (`slot_bytes[i] == val_mem(slots[i])`) and `Frame.stack_bytes`
     (`stack_bytes[i] == val_mem(stack[i])`), maintained at every slot/stack write, move, push, pop and frame
     creation (`store_slot_b`/`store_slot_accounted`, `push_val_known`/`push_val`/`pop_val_b` helpers).
     `MakeArray`/`MakeMap` compute their container `val_mem` from cached operand byte sizes during their
     existing O(n) pop pass (`64 + sum(elem bytes)` and `64 + sum(elem bytes + key.len + 24)`), so `val_mem`
     is not recomputed over the container. In-place stores and place built-ins apply exact deltas (`dm` from
     the path-leaf delta plan, `mdelta` from `run_builtin`) to both `mem_bytes` and `slot_bytes[root_slot]`
     in O(1) without walking the root. On non-catchable limit failures mid-builtin, catches resync
     `slot_bytes`/`mem_bytes` before re-failing so `Vm.recount_mem() == vm.memory_used()` on EVERY exit
     (`Done` or `Failed`), and equals baseline `0` after `Done` on a fresh VM.
   - Whole-container recursive `val_mem` now runs only at value birth for uncached arrivals (host values,
     constants), at O(size) operations that already walk the value (clone pre-charge on big non-scalars,
     equality, display, limits checks) or once at HOF build/finish/drop. No O(1) element operation walks a
     container. Step charges match real work:
     * O(1) steps & real work: local array `push` (direct-slot fast path for `arr.push(local_int)` plus
       allocation-free non-cloning general path after `builtin_preflight` validates all non-limit errors
       before taking the leaf; preflight failure restores `recv_leaf` via `place_store`), `pop` at end,
       `a[i]` read/store, `m.k` read, `len`, slot loads/moves, for-loop steps. Large value copies (`vmem > 256`)
       still charge `vmem/64 + 1` copy steps before cloning. Removed the old per-push receiver deep clone
       (`run_arg = recv_leaf.clone()`) and `leaf_mem/64` step tax.
     * Sorted-map insert (`m[k] = v` new key and `insert`): `O(log n)` key comparison (`probes/4` step charge in
       addition to place work steps) plus cheap shift charge of `fs.len() / 64` steps (1 step per 64 moved
       `MapField`s, matching prompt's example), pre-charged before `fields.insert`. Array `insert`/`remove`
       keep `~1 step` per shifted `Val` (`4 + xs.len()`) because moving a `Val` slot is real O(n) work that
       must stay bounded; `m.insert` map branch used `fs.len()/64` then (superseded by `map_btree_step_cost` in round 9 item 2).
     * HOF `map`/`filter`/`reduce` are O(n) charged steps (`map` of 10k ~57k steps, full loop with push setup
       ~157k steps < 300k default). `sort` replaced O(n²) insertion sort with bottom-up merge sort: native
       `sort` merges one pass per VM turn charging per-compare and per-move steps (`O(n log n)` real work and
       steps; 10,000 reverse ints sort costs ~0.4M steps total including push build, fits default 1M), and
       `sort_by` steps its merge per VM frame with comparator callbacks (`O(n log n)` comparisons and bounded
       monotonic indices so inconsistent comparators still terminate). Both leave the input array unchanged.
   - `Script` carries `consts` embedded; CLI defaults differ from library defaults on purpose: library
     `Limits.default()` keeps `max_steps = 1_000_000` and `max_memory = 64 MiB` for untrusted code, whereas CLI
     defaults to **no step limit** (`max_steps = u64::MAX`) and a larger bounded memory limit so runaway
     memory bombs stop on `max_memory` and long legitimate scripts run unrestricted. CLI `--max-steps N` and
     `--max-memory N` flags (anywhere on the command line) restrict a specific invocation. Consequently pure
     CPU infinite loops under bare CLI run until interrupted or until `--max-steps` is passed; passing e.g.
     `--max-steps 2000000` lets every review hostile script finish its setup (setup never trips the limit)
     and stop its loop in a fraction of a second.

### Milestone 5 interpreter speed before/after

Safe, general VM improvements (no benchmark-specific cases):
- Counted range-loop superinstructions `ForRangeGuard` / `ForRangeStep` replace the per-iteration
  `LoadLocal`+`LoadLocal`+`Lt/Le`+`JumpIfFalse`+`ForRangeNext` sequence (5 VM dispatches) with one bottom
  step op per iteration (plus a single guard check before the loop), keeping `continue` targeting the step
  op and overflow-safe `i64::MAX` handling.
- Local compound-assignment superinstructions `LocalBinInt` / `LocalCompound` fuse `x += y`, `x -= 1`, etc.
  on local variables into one dispatch with inline checked Int Add/Sub/Mul (generic `bin_arith` fallback
  for other types), and `Sub` got an inline Int stack fast path.
- Fewer call allocations: `CallScript` uses `push_direct_call_frame` popping arguments straight from the
  caller's operand stack into the callee's preallocated slots (no intermediate `cargs` or per-arg `mems`
  Vecs), and `.Return` recycles cleared slot/byte-cache Vecs through a bounded (64-frame) pool. Cold opcode
  bodies (`CallBuiltinPlace`, `StorePlace`, closures, `CallCode`, `CallValue`, `MakeMap`) were extracted into
  helper functions, shrinking `step_one` from 45,050 B / 1,583 spills / 123 bounds traps to 35,416 B / 1,215
  spills / 76 bounds traps.

Exact benchmark command (Blood 0.0.25, `blood bench` compiles with `-O3`; baseline was commit `dd1f72e`
run immediately before the after run on the same machine to reduce load variance; machine is shared and
load average varied 10–17 across runs, so compare ratios within each same-run column):

```sh
blood bench --samples 11 --warmup-ms 80 --min-ms 150
```

| Benchmark | Baseline bs median ns | After bs median ns | Baseline Lua ns | After Lua ns | Ratio bs/Lua before -> after |
|---|---|---|---|---|---|
| `loop_20k` counting loop | 10,026,068 | 1,116,160 | 1,141,277 | 1,037,264 | **8.78x -> 1.08x** (M2 table was 2.57x) |
| `fib12` recursive calls | 408,292 | 211,856 | 96,306 | 86,154 | **4.24x -> 2.46x** |
| `array_build_3000` | 1,194,008 | 612,738 | 1,209,573 | 1,053,544 | **0.99x -> 0.58x (bs faster)** |
| `array_iter_1500` | 2,322,257 | 868,322 | 593,215 | 573,602 | **3.91x -> 1.51x** |
| `nested_store_10k` | 11,077,926 | 6,691,954 | 5,848,216 | 5,353,396 | **1.89x -> 1.25x** |
| `local_handoff_64` | 1,055,364 | 381,323 | (not like-for-like) | - | - |

Absolute improvements: counting loop **9.0x faster** (10.03 ms -> 1.12 ms; reaches ~parity with Lua at 1.08x);
recursive call benchmark `fib12` **1.93x faster** (408 µs -> 212 µs); array build **1.95x faster**; array
iteration **2.7x faster**. Deterministic `cost.py` plain counting loop steps dropped from 9.1 per iteration
to ~2.5 per iteration because each iteration now executes 2 real VM instructions (`LocalCompound` +
`ForRangeStep`) instead of 9 — charged steps track the reduced real dispatch count.

`blood profile` commands (profiled CLI runs script files `.work/prof_fib.bs` and `.work/prof_loop.bs`, median
of 5 runs, static binary analysis of `step_one`):

```sh
blood profile bloodscript_cli.main --runs 5 --limit 8 -- .work/prof_fib.bs
blood profile bloodscript_cli.main --runs 5 --limit 8 -- .work/prof_loop.bs
```

- `prof_fib.bs` (`fib(24)`): wall 204.68 ms -> 82.12 ms; instructions 755.24M -> 561.37M; `regime` improved
  from `ALLOCATOR_BOUND` to `MIXED` (alloc count 900.4K -> 300.2K).
- `prof_loop.bs` (1M counting loop): wall 792.71 ms -> 61.24 ms (wall includes process startup and script
  compilation); instructions **2.395B -> 443.67M** (5.4x fewer executed instructions); branch misses
  2.29M -> 631.3K. Static `step_one` code size 45,050 B -> 35,416 B, spills 1,583 -> 1,215.

## Milestone 5 hardening notes

### Trap-source audit (all non-test `src/` reviewed)

There are **zero** `assert` and **zero** `.unwrap` calls in non-test `src/` files (`Vec.pop()` results
always use `??` fallback or are guarded by `len` checks). `limits` values are never added without
checked/capped arithmetic (`max_value_depth` is capped to `min(value, 512)` before adding `+ 1`).

| Trap class | Where it could happen | Fix / proof of non-trap |
|---|---|---|
| Integer arithmetic overflow | `+ - * / %`, unary `-`, local compound ops, range loops | Script ops use `checked_add/sub/mul/div/rem/neg` catching `std.Overflow`/`DivByZero` into positioned script errors. `LocalBinInt`/`LocalCompound` inline checked Int paths. `ForRangeStep`/`ForRangeNext` only compute `iv + 1` after `iv != i64::MAX`. |
| Limit-field arithmetic (`u64::MAX` limits) | `max_value_depth + 1`, memory byte sums, `max - used` headroom | `dcap = min(max_value_depth, 512)` used before all `+1` depth-cap math (fixed a real `u64::MAX` `max_value_depth` overflow in `StorePlace`). `mem_bytes` sums use `sat_add_u64` and `val_mem` caps at `4e18` (< `i64::MAX`); `hof_state_mem` uses saturating addition. All headroom checks test `extra > max` before `max - extra`. |
| Signed/unsigned & float conversions | `i64.to_u64()`, `u64.to_i64()`, `u64.to_u8()`, `f64.to_i64()` | Every `i64.to_u64()` site is guarded by `>= 0` (`step_index`, `array_index_arg`, `apply_store`, `index_get_value`, `SlotIndexGet`, `pre_index_int`). Only `to_u8` is `(x >> sh) & 255` (`0..255`). `.to_i64()` on `u64` applies to lengths/`val_mem` (`<= 4e18`) far below `i64::MAX`. Float `.to_i64()` (in `B_TO_INT`, `Op.ToInt` VM arm, `compare_int_f64`) runs only after `!is_nan`/`is_finite` and `[-2^63, 2^63)` range checks. |
| String slicing & `.byte(` | lexer slices, quoted display slices, `push_src_slice` | `byte_at` guards `i < s.len()`. `push_src_slice`, `push_quoted_str` and `${...}` slice check `is_char_boundary` and `b <= len`; `${...}` slice failure raises positioned syntax error rather than trapping. UTF-8 lead masks ordered non-overlapping (`0x80` continuation, `0xC0` 2-byte, `0xE0` 3-byte, `0xF0` 4-byte). |
| Container indexing / stack underflow | VM `code[ip]`, `slots[s]`, `places[pid]`, `fns[fi]`, `stack` pops | Every bytecode operand index is bounds-checked before indexing (`ip < code.len()`, `slot < slots.len()`, `pid < places.len()`, `fi < fns.len()`, etc.). Call/builtin/store arms verify `stack.len()` against `argc`/`nix` before popping; `Vec.pop()` uses `??`. `map_search` binary search keeps `lo < hi` so `mid < len`. |
| Place / store recursion & partial mutation | `place_read`, `apply_store`, `take_steps` on nested paths | Path `steps` length comes from place AST bounded by AST height `<= 512` (plus `sidx > 1024` guard). `place_store` applies after read-only `place_store_delta` validation (no partial mutation on error). `take_steps` restores `root` on every error branch. |
| Host stack recursion on values | `val_eq`, `val_display`, `val_mem`, `clone`, `drop`, sort | Explicit depth caps: `val_eq_depth` 512, `display_into` 512, `val_mem_depth` 256, `val_depth_bounded` 513, `val_within_depth` `cap <= 512`. `val_mem` caps at `4e18`. `clone`/drop operate on values capped at 512 nesting (tested at depth 150–512). Sort is bottom-up merge sort state machine on VM frames (`O(n log n)`), never host-recursive. |
| Parser/compiler recursion | `parse_expr`, `${}` strings, AST walks | `p_enter` and AST node heights bounded by `min(max_parse_depth, 512)`; string interpolation lexer depth cap 32; compiler free-name/unit walks bounded by AST height `<= 512` and unit capture fixed-point loop iterates monotonically over bounded capture sets. |

### Fuzz and property tests in Blood

Two complementary Blood harness mechanisms are used (`src/m5_fuzz_tests.blood`):

- **`std.Tape` fuzz tests (`blood test --fuzz`)** run on Blood's VM lane. Compiler `SecureMap` maps seed
  their SipKey from `std.perf.now_ns()` (`compile_sip_key`) so any test calling `Engine.compile` has a
  time-read effect and Blood refuses it on the VM fuzz lane (`host effects require native execution`).
  Therefore the `--fuzz` tape tests fuzz pure `lex` and `parse_ast` (which have zero host/time effects)
  over `t.bytes` ASCII byte soup, `t.utf8` random UTF-8 strings and multi-step token mutations of valid
  programs, with random depth caps `1..=300`. Raw unmodified invalid-UTF-8 file bytes are additionally
  fuzzed externally through the built CLI binary (see results below).
- **Seed property/fuzz tests `(seed: u64)` (`blood test --seeds`)** run natively at full speed and cover
  parser+compiler+VM mutated scripts and generated well-formed expressions, random small `Limits`
  (including `max_steps`, `max_memory`, `max_string_len`, `max_value_depth`), exact `recount_mem ==
  memory_used` after every exit and baseline `0` on `Done`, random pause/resume slices matching
  uninterrupted results and host `ctx` counters, VM reusability after catches and 600 alternating
  host-called throwing/clean calls under a 120 KB memory cap, and display-container parse-back
  round-trips (`$$` escaping fixed a real bug where strings containing `$` inside arrays/maps re-parsed
  as interpolation).

Measured runs on this machine (all exit 0, zero failures, zero refusals):

```sh
blood test                                  # full suite incl. tape defaults (VM lane, 8 seeds each)
blood test --fuzz 300 -k "tape fuzz"         # 600 cases passed; corpus sizes 56 and 84; 0 bad
blood test --seeds 200 -k "generated well-formed"
blood test --seeds 200 -k "random pause and resume"
blood test --seeds 100 -k "compiler and VM fuzz"
blood test --seeds 100 -k "displayed containers parse back"
blood test --seeds 100 -k "caught errors leave VM"
```

External raw-byte CLI fuzz: 4,000 random byte-mutated script files (including arbitrary invalid UTF-8
bytes `0x00..0xFF` inserted/overwritten) run through `.work/bs` with `--max-steps 2000000
--max-memory 33554432` under `ulimit -v 4000000` and a 5 s timeout: **4,000/4,000 exited cleanly (0, 1 or
2), 0 signals and 0 timeouts**.

### Hostile embedding hardening

- `FnInfo.code_hash` hashes function metadata and every instruction operand (`op_h`); `FnValue`
  records `code_hash` at creation (`MakeFnRef`, `MakeClosure`, `LoadSelfFn`). `CallValue`, `Engine.call_val`
  and HOF callbacks reject `FnValue` whose `code_hash` does not match `script.fns[fn_index].code_hash`
  (and out-of-range `fn_index`), returning positioned script errors instead of calling a different
  script's function at that index. Scope chunks share accumulated `FnInfo`s with unchanged
  `code_hash`, so same-scope closures keep working across chunks.
- Hostile tests in `src/m5_hostile_embed_tests.blood` cover: natives returning >1 MiB strings and
  150-deep nested arrays (limit errors, never catchable); re-registering functions between runs
  (same arity runs new body; new arity/kind refuses with `native registry mismatch`) and between
  `Runner` slices (safe, deterministic result, exact memory); wrong-script and wrong-scope function
  values (script `CallValue`, `e.call_val`, HOF callback) rejected with `function value belongs to a
  different script or scope` (or positioned index-range error when index exceeds target `fns`); stale
  and wrong-kind handles (also in M4 tests); huge native `c.err` messages (larger than `max_string_len`
  becomes non-catchable string-length limit error; within `max_string_len` catchable intact with exact
  `recount_mem`); empty and 32 KB native names and empty-name constant collision rules (constant name
  colliding with native name is a compile error; non-colliding empty const names fine); every `Limits`
  field set individually and together to `0` and `u64::MAX` over 7 script categories (168 runs, zero
  traps, `recount_mem == memory_used` on every exit).

## Status

### Milestone 1 (walking skeleton): done, review defects fixed

Package `bloodscript` (`src/`, `caps: []`, toolchain `0.0.25` in `workspace.blood`) plus workspace members
`cli`, `bench` and `spikes/embedding`. The 5 milestone-1 review defects were fixed first, each with
regression tests (and pre-fix failures/crashes reproduced):

1. AST chain host stack overflows: node heights tracked on all AST nodes, `max_parse_depth` (hard cap 512)
   bounds AST height and parser recursion (`else if` included), so collector/compiler walks are bounded.
2. String-doubling `arena_out_of_memory`: `max_string_len` (default 1 MiB) and `max_memory` (default 64 MiB)
   on `Limits` checked before allocating; `mem_bytes` tracked on stack push/pop, slot writes and native
   returns; large copies and slot allocation charge steps proportional to size.
3. 70,000-parameter compile cost: caps `max_params` 255, `max_args` 255, `max_slots` 65,535; compiler
   local, function and native lookups are non-quadratic (`std.SecureMap` maps).
4. Bare native indices: `Script` stores `native_fp` verified in `Engine.run` (`native registry mismatch`);
   duplicate `register` replaces in place at the same index (tested).
5. `if`/`while` non-boolean condition errors point at the condition expression span.

### Milestone 2 (values): done

What works now (tested across the workspace including `spikes/embedding` and benchmark parity tests):

- Values: `unit`, `bool`, `i64`, `f64` (rules in Decisions 3), strings with escapes and `+` concatenation,
  arrays `[...]` and object maps `#{ key: val, "k 2": val }` (`Val.Arr`, `Val.Obj` with sorted keys).
- Indexing `a[i]` (and `m["key"]`), fields `m.key`, nested in-place assignment `a.b[2].c = x` and compound
  `+= -= *= /= %=` with index expressions evaluated exactly once; out-of-range index and missing key are
  script errors with exact line/column. Copy semantics on `let`, assignment, storage and call arguments.
- `for x in array`, `for i in a..b` and `a..=b`, `while`, `loop`, `break` and `continue` (value `break` added
  in milestone 3 hardening), `fn` with recursion, `return`, last expression result; operand stack stays balanced across jumps inside
  expressions. String interpolation `"$x ${expr}"` with inner positions and `$$` escape.
- Method calls `x.f(y)` with by-reference place receivers (`a.push(1)`, `m.items.push(1)` mutate in place
  without copying containers) and non-place value receivers; built-ins `len`, `push`, `pop`, `insert`,
  `remove`, `contains`, `keys`, `values`, `to_string`, `type_of` (plus `to_int`, `to_float`). Method
  semantics, map rules and float rules in Decisions 3–6.
- Limits: `max_steps`, `max_call_depth`, `max_parse_depth` (also AST height), `max_string_len`,
  `max_memory`, `max_value_depth`, `max_params`, `max_args`, `max_slots`, and `max_source_len`
  (default 1 MiB source bytes, checked before lexing/parsing), all on `Limits`. The CLI accepts
  `--max-steps N` anywhere alongside `-e EXPR` or a file path.
- Move-on-last-use for last-use variables in non-loop top-level statements; benchmark numbers above.
- Benchmark suite in `bench/` (`blood bench`) compared with pure-Blood `pkg/lua`; hash-free map choice
  benchmarked and justified (map structure later updated to B+ tree `ScriptMap` in round 9). `README.md` documents usage.

Historical milestone-2 deferrals are all closed by milestones 3–6 (labelled loops, map iteration, HOF and
numeric library, fuzzing, REPL and examples are all delivered). Still-true design choices: maps have string
keys only; user/native method sugar passes the receiver by value; move-on-last-use is conservative.

### Milestone 3 (control and errors): done, review hardening applied

Delivered features (verified by workspace tests across the library, `cli`, `bench` parity and
`spikes/embedding`, with `blood check`, `blood lint` and `blood test` clean):

- Closures `{ x => ... }`, `{ a, b => ... }`, `{ => ... }` with value capture at creation, nested and multi-level
  captures, closures stored in variables/arrays/maps, passed and returned; named functions as values;
  runtime arity/type checks for `f(1)`, `m.handler(1)`, `a[0](1)` and field-value calls; captured data in
  memory accounting; function equality (`fn_index` + captures) and display (`<fn NAME>`) tested.
- Higher-order methods `map`, `filter`, `reduce`, `each`, `any`, `all`, `find`, `sort`, `sort_by` as VM frames
  with no host recursion; callbacks that throw, return early or nest higher-order calls work; inconsistent
  comparators terminate without trapping.
- `match` expressions with literal/unit patterns, `|` alternatives, integer ranges, binding names, `_` and
  `if` guards; non-match is a positioned script error.
- `throw`/`try`/`catch` as specified in Decision 9: runtime and host errors catchable as `{message, line, col}`
  maps, thrown values arriving as themselves, limit errors never catchable, operand stack/locals/frames/
  memory accounting restored on unwind. Verified with 50,000 throws from nested expressions, loops,
  callbacks and nested tries under a 60 KB `max_memory` cap matching the result of an uncapped-memory run,
  plus 2,000 unwinds out of HOF callbacks under an 80 KB cap.
- `ScriptError.trace` bounded to 32 `TraceFrame { name, line, col }` entries (innermost first) on uncaught
  script errors, host errors and limit errors; `display()` formats `at NAME (line L, col C)` lines and the
  CLI prints them to stderr (verified with the built CLI binary on stderr and exit code 1).

Review Part 1 hardening also completed in this round (each with regression tests):
- 1- to 4-byte UTF-8 characters safe across strings, escapes, interpolation, map keys, comments and columns
  (width decode masks fixed; `push_src_slice` char-boundary guarded).
- Size-proportional pre-work step charges on all non-constant-time ops and built-ins (`insert`, `remove`,
  `keys`, `values`, `contains`, equality, display, concat, interpolation, place walks), so unbounded shifting
  loops hit the default step limit in well under a second.
- Leaf missing map keys insert on `=`; exact mixed `i64`/`f64` `==`/`!=` and orderings without 2^53 rounding;
  strict non-trapping `to_int`; overflow-safe inclusive `..=` ranges; `loop` as an expression with
  `break value`; strings quoted and escaped inside container display; built-in name collision rule for
  `const` (user `fn` shadowing on free calls was added in round 7); CLI `--max-steps N` and `max_source_len`.

Milestone-3 embedding, fuzzing and REPL gaps were closed in milestones 4–6. Remaining HOF and method-sugar
semantics are listed once in the current tradeoffs section below.

### Milestone 4 (embedding): done, third-review hardening applied

Third-review Part 1 fixes landed first (`71cc4b2`, `c5a0d73`), each with deterministic regression tests
that failed before the fix (internal `Vm.work_units` container-slot walk counter, not wall clock):
- Root cause of HOF quadratic time: `step_hof_frame` recomputed `hof_state_mem` (scanning all `items` and
  `out` elements) on every element transition. Now `hof_state_mem` runs only once at build and once at
  finish/drop (releasing exact residual HOF memory; moved result fields release their contribution at move
  time so `vm.mem_bytes` stays exact). Per-element HOF memory is updated incrementally by element value
  (`hof_push_out`/`hof_set_val`). Root cause of `a[5] = i` O(n) cost: `.StorePlace` scanned the entire root
  container with `val_mem` twice per store; now `place_store_delta` plans the path read-only and returns
  exact leaf memory delta plus map-insert shift work (charged in steps before applying), and `place_store`
  applies without scanning or failing mid-way. Copying/large container walks (`SlotIndexGet`, `LoadIndex`,
  `LoadField`, `push_val`) pre-charge size-proportional steps and memory headroom; caught builtin/method
  errors on nested places restore the receiver container and leave it byte-identical in the slot.
- Before/after wall-clock (`blood build cli -o .work/bloodscript` dev binary, `-e` wall time including
  process start and script array literal construction, this host):
  `map` 4,000 ints: 776 ms -> 11 ms; 8,000: 3,839 ms -> 24 ms; 16,000: 5,378 ms (reviewer measurement) -> 84 ms
  measured now. `filter` 4,000: 1,147 ms -> 18 ms; 8,000: 4,167 ms -> 29 ms. `reduce` 4,000: 846 ms -> 14 ms;
  8,000: 2,726 ms -> 26 ms. 1,000 `a[5] = i` stores: 4,000-element array 259 ms -> 10 ms; 16,000-element array
  612 ms -> 28 ms (including literal construction). Hostile `loop { a[5] = 1 }` and `loop { a.map(...) }`
  over a 10,000-element array stop at the default 1M step limit in ~92–186 ms (well under 1 s). Deterministic
  `work_units` ratios now pass: map/filter/reduce N=4,000 <= 6x N=1,000; 2,000 stores at N=8,000 <= 2x N=1,000.
- README states explicitly that `map`, `filter`, `sort` and `sort_by` return a new array and leave the
  original array unchanged (also `PLAN.md` Decision 7).
- Non-closure brace literals `{ ... }` parse as block expressions when the tokens after `{` do not form a
  closure parameter list (`{ => ...` or `ident (, ident)* =>`); `{ => { c += 1` newline `c } }` now works and
  returns 1. `{ }` evaluates to unit `()`.

Delivered features (verified by workspace `blood test` suites and doc-block tests):

- Pure and `Host` service natives mixed in one script (`run_with_host`, `needs { bloodscript.Host }`); host
  service errors and `c.err` errors catchable at exact call-site line/column; limit errors never catchable.
- `Val.Handle { kind, id }` with identity equality, `<Kind #id>` display, `type_of` `"handle"`, `HandleTable`
  O(1) lifetime/staleness checks (`c.check_handle`), method dispatch to registered natives (`file.read()`).
- Full `Call` typed helpers and `FromVal`/`IntoVal` conversions; messages name function and argument.
- Host calls `e.call` and `e.call_val` (fresh VM per call; 500 calls under 80 KB and 1,000 under 100 KB memory
  caps without leak); compiled scripts reused across contexts.
- Persistent `Scope` (globals set/read from host, `let` globals and earlier `fn`s and closures kept across
  chunks, reusable scope chunk scripts; 500 runs under 150 KB memory cap without leak).
- Host constants, function docs and `e.registered()` listing; per-run limits (`run_with_limits`) and stats
  (`run_with_stats`, `RunStats`, `Vm.steps_used`/`memory_used`); pausable `Runner.run_for(budget)` resuming to
  exact results and preserving real step-limit errors.
- `examples/embed/` order-rules engine uses every milestone 4 feature and is tested and runnable
  (`blood run example_orders.main`, exit 0). `docs/embedding.md` code blocks verified verbatim.
- Library usable as Git dependency via `blood pkg add github:xmonader/bloodscript --branch main` (selector required by Blood; tested against GitHub
  `branch: "main"` and locally against a commit SHA `file://` URL with `blood pkg lock`/`check`/`test`).

Fuzzing, REPL and golden example gaps recorded at milestone 4 completion were delivered in milestones 5 and 6.

### Milestone 5 (hardening): done

- Part 1 round-4 fixes landed before milestone 5 work (`dd1f72e`): parallel frame byte caches
  `slot_bytes`/`stack_bytes` keep `val_mem` O(1) at slot/stack ops; local array push direct fast path;
  builtin preflight before taking place receiver leaf; sorted-map insert shift priced at `1 step per
  64 moved` (`fs.len()/64`) plus O(log n) key search steps; merge sort replaces insertion sort (`O(n log n)`
  real and charged work). Deterministic step acceptance tests in `src/m5_cost_tests.blood` pass: exact `RunStats.steps` at N=10,000 (including push build) are push **40,012** (<300k), 10,000 map inserts **934,081** (<1M), map **95,019**, filter **95,019**, reduce **90,018**, full `for` **175,024** (each <300k), all doubling ratios <= 2.3.
- CLI defaults now have no step limit (`u64::MAX`) and a larger 256 MiB memory limit, with `--max-steps`
  and `--max-memory` flags; library `Limits.default()` stays 1M steps and 64 MiB. With `--max-steps
  2000000` all review scripts in `.work/res.py` and `.work/m3.py` pass (`ok` on every hostile entry; setups
  finish and loops stop in 0.01–0.40 s, all under 1 s). Under bare unlimited-step CLI defaults pure CPU
  infinite loops do not stop by design (documented in `docs/security.md`).
- Property tests and VM tape fuzz tests (`src/m5_fuzz_tests.blood`) plus trap audit and hostile embedding
  tests (`src/m5_hostile_embed_tests.blood`) delivered and clean under `blood test`, `--seeds` and
  `--fuzz`. Displayed container strings now escape `$` as `$$` so display text parses back equal.
- Interpreter speed improved with superinstructions, direct call frames and frame pooling; exact
  `blood bench` and `blood profile` before/after numbers and commands recorded in Milestone 5 speed
  section above. `sort`, `map`, `filter`, `reduce` over 10,000 stay well under default budgets.
- `docs/security.md` documents sandbox guarantees, non-guarantees and limit selection. `Makefile`
  (`make check`) and `scripts/check.sh` run the whole gate and independent hardening checks in parallel;
  no GitHub CI workflow added (no guaranteed hermetic Blood 0.0.25 installer on hosted CI runners).
- Display of `$` inside nested strings now uses `$$` escaping; re-parsing a displayed array or map
  yields an equal `Val` (top-level string display still raw per Decision 6).

REPL and milestone-6 library gaps recorded at milestone 5 completion were delivered in milestone 6; the CLI
runs files, `-e EXPR`, stdin, scripts with shebangs and an interactive/piped REPL.

### Part 1 round-6 regression fixes (fib12 calls and stack trace attribution)

- **Recursive call speed (`fib12`)**: profiling (`blood profile --bin .work/bs-sym --sample`) showed hot
  samples concentrated in `step_one` (65.9% inclusive), `pop_val_b` (12.2% self) and
  `push_direct_call_frame`/`push_val` (~5% each). Disassembly showed `fib` body compiled to 16 ops:
  `n < 2` took 4 ops (`LoadLocal`, `ConstInt`, `Lt`, `JumpIfFalse`) and each `n - 1` took 3 ops
  (`LoadLocal`, `ConstInt`, `Sub`). Added two general superinstructions:
  `PushLocalBinInt(slot, BinOp, IntLit)` (fuses `local op int_literal` expression into one stack push
  with inline checked Int Add/Sub/Mul and `bin_arith`/`add_values` fallback preserving exact type and
  overflow/div-zero errors) and `LocalCmpJump(slot, IntLit, BinOp, target)` (jump-if-false on local
  comparison `Lt/Le/Gt/Ge/Eq/Ne` with non-Int `bin_arith` fallback and no operand stack traffic), emitted
  for `.Binary` local-int ops and `.If`/`while` comparison conditions. `LocalCmpJump` is patched by
  `patch_target` and hashed by `op_h`. Also added `@inline` on `pop_val`/`pop_val_b`. Frame setup memory
  pre-charges and atomic frame pushes from the stack-trace fix keep every safety check (max_steps,
  max_memory, call depth, bounds, overflow, `recount_mem`) intact.
  Measured (`blood bench --samples 11 --warmup-ms 80 --min-ms 150`):
  `fib12` **211,856–256,536 ns before** (`~2.6x` Lua, reviewer measured `~2.5–2.7x`) -> **108,524 ns
  after** vs Lua **80,593 ns** = **1.35x** (target <= 1.5x). Full run also measured `loop_20k` 852,834 ns
  vs Lua 816,023 ns (1.05x), `array_build_3000` 464,632 vs 881,877 (0.53x), `nested_store_10k` 3,644,458
  vs 4,796,623 (0.76x). Every deterministic step-ceiling test in `src/m5_cost_tests.blood` still passes.
- **Stack trace attribution on callee return**: `.Return` popped the callee frame before `push_val(ret)`
  could charge `copy_extra_steps` for a large return value, so a step-limit failure there unwound with
  the caller (`<main>`) as innermost frame while carrying the callee `Return` line/col. Fixed by popping
  `ret` with `pop_val_b` and charging result-push steps **before** popping the frame, then completing
  frame release and an infallible post-release push. `push_script_frame` likewise builds and charges
  local `slots`/`slot_bytes` before `vm.frames.push` so failed setups never leave partial frames.
  Regression test `src/m6_part1_tests.blood` sweeps step budgets 40..3,000 and fails if any limit hit on
  line 1 (`f`'s return) names any frame other than `f` (failed pre-fix with 490 mismatches).


## Milestone 6 decisions (language, stdlib, modules, CLI, examples and docs)

### Language additions

- Literals: hex `0x`/`0X`, binary `0b`/`0B`, digit-grouping `_` strictly between digits; raw backtick strings
  `` `...` `` (no escapes, no interpolation, multi-line allowed); quoted `"..."` strings already allow literal
  multi-line newlines and escapes `\n \r \t \\ \" \0` with `$$` for literal `$`. Shebang `#!` at byte 0 skipped.
- Bitwise operators `& | ^ ~ << >>` on `Int` (other types are positioned script errors). Shift amounts must be
  in `0..63`; `<<` wraps 64-bit two's complement bits, `>>` is arithmetic floor shift. Compound bit assignments
  `&= |= ^=` and `<<= >>=` compound assignments are supported (round 9 item 4).
- `in` operator is sugar for `contains(container, item)` at comparison precedence 6 (`2 in arr`, `"k" in map`,
  `"sub" in str`). String `< <= > >=` compare via `std.text.cmp`. String `s[i]` returns a 1-character string
  and slices `s[a..b]`, `s[..b]`, `a[1..]` are half-open non-negative character (string) or element (array)
  ranges (`..=` slices rejected with message saying `..` is exclusive).
- String `.len()` counts **characters** (`std.text.char_count`) and charges `2 + byte_len/16` steps because
  counting walks UTF-8 bytes; `max_string_len` still budgets **bytes**. `m.get(key[, default])` and `m.has(key)`
  added. Leading `.` on the next line continues a method chain.
- `const`: top-level `const` folds constant expressions into `Script.consts` (so visible in all functions
  and closures via `LoadConst`; `NameSets.const_names` excludes them from closure free-variable capture).
  Non-constant top-level initializers are compile errors (`"constant initializer must be a constant expression"`);
  local `const` uses a local slot tracked in `CState.const_slots` (assignment rejected by compiler with
  `"cannot assign to constant '...'"`). Script `const` names collide-check against other script consts, host
  constants, natives, global fns and reserved builtins.
- `for` loops: parser keeps `ForArr` for 1-var non-range loops and adds `ForEach` for 2-var loops, lowered via
  `Op.ForInSeq` and `Op.ForInVar` slot ops. `ForInSeq` builds a snapshot array for strings (array of 1-char
  strings) and maps (`arr_slot` values, `aux_slot` keys) with atomic slot commit after all memory and step
  checks pass, while arrays are moved into `arr_slot` without a snapshot. Selectors bind: 1-var map -> key,
  1-var array/string -> element/char, 2-var array/string -> index and element/char, 2-var map -> key and value.
- Labels: `'name: loop` is supported both as statement (`StmtKind.Labeled` on loops/for) and as expression on
  `loop`/`while` (`ExprKind.Labeled`), so `break 'name value` and `continue 'name` work across nesting.
  `while` is also accepted as an expression prefix (`let x = while cond { ... }`).

### Standard library and JSON rules

- New non-mutating built-ins are IDs >= `B_STD_MIN` and always compile through `Op.CallBuiltinValue` (so no
  place preflight is needed and no mutating place leaf is taken). VM `CallBuiltinValue` charges
  `builtin_step_cost` **before** calling `run_stdlib_builtin`; every step cost amortizes internal walks and
  pre-charges quadratic (`unique`, `group_by` finish) or `O(n log n)` (`sort_desc`) work. String-producing
  functions pre-check `max_string_len` and `headroom` before allocating (`repeat`, `replace` exact length via
  `count`; `pad` exact byte length precomputed). Pure/non-place `len`/`get`/`has` behavior unchanged.
- Overloads resolved by argument count or receiver type at run time (method names are strings in bytecode):
  `min`/`max` take either 1 array argument (returns min/max element or `()` on empty) or 2 numeric arguments
  (exact mixed int/float comparison, preserves winner type); `slice` and `reverse` work on arrays and strings;
  `find` stays an HOF name in `hof_by_name` and VM `.StartHof` dispatches to string character-index `find`
  (returns char index or `-1`) when the receiver is `.Text`. `sort`, `sort_by`, `map`, `filter`, `map_values`
  and `filter` on maps return new collections and leave inputs unchanged.
- HOF extensions: `map_values` (map -> map, callback arity 1 value), `filter` generalized to accept map
  receivers (callback arity 1 value -> filtered map), `group_by` (array -> map keyed by string callback
  result, callback arity 1). Source keys for map HOFs are held in `hs.pivot` (`Val.Arr` of key strings) and
  output keys in `hs.out_keys: Vec<Val>`; `hof_state_mem` includes `out_keys` and is evaluated only at HOF
  build, finish, frame release or full recount (never per element), so per-element memory accounting stays
  incremental and exact. Map `filter` and `map_values` produce sorted-key maps without re-sorting.
- Array edge conventions: `flatten` flattens nested arrays one level and keeps scalar elements in place;
  `first`/`last` and 1-arg array `min`/`max` return `()` on empty arrays; `fill(v)` returns a new array of the
  same length filled with copies of `v` (pure); `unique` preserves first-seen order using `val_eq` with
  pre-charged `O(n^2)` steps; `group_by` requires string keys and pre-charges `O(g^2)` grouping work.
- Numbers: `abs` checked on `i64::MIN`; `clamp` checks `lo <= hi` and rejects NaN bounds; `floor`/`ceil`/`round`
  pass `Int` through as `Int` and return `Float` for `Float` (`round` half away from zero); `sqrt` negative
  input gives IEEE NaN; `pow` returns `Float` via `std.f64.pow`; `sin`/`cos`/`tan` radians; `log` is natural
  log (`ln`). `format` is overloaded by first argument type: `.Text` -> `{}` template with `{{`/`}}` brace
  escapes and exact argument count (strings inserted raw via `val_to_string_limited`); non-Text numeric ->
  `format(x, decimals)` with `decimals` Int in `0..=18` (Int exact decimal digits + `.` zeros, Float via
  `std.text.fmt_f64_fixed` round half away from zero, NaN -> `"NaN"`, infinities -> `"inf"`/`"-inf"`).
- JSON (`src/json.blood`, pure `caps: []`): `json_parse` maps objects to sorted maps (duplicate keys last-wins),
  arrays to arrays, numbers to `Int` when integer syntax fits `i64` else finite `Float` (non-finite float
  overflow rejected), strings with full JSON escapes and validated UTF-16 surrogate pairs, and `null` to unit
  `()`. JSON parse errors have JSON-relative 1-based `line`/`col` and message `"json parse error: ... (at line
  L, col C)"`. `json_stringify` emits compact JSON with sorted keys, `null` for `()`, escapes control bytes as
  `\b \f \n \r \t` or `\u00XX` and appends `.0` to integer-looking finite floats so Floats round-trip; rejects
  NaN/infinite floats, functions and handles with positioned script errors. Nesting cap is
  `min(max_value_depth, 128)` for both directions.

### Modules design

- Host resolution uses `pub service ModuleLoader { fn load(path: str, importer: str) -> ModuleFile fails { ScriptError } }`
  returning `ModuleFile { path, source }` (`path` canonical module identity). Library API:
  `Engine.compile_modules(src, importer_name)` and `Engine.run_modules(src, importer_name, ctx)`
  (`needs { ModuleLoader }`). Library `caps` stays `[]` (only the service boundary, like `Host`).
- Implementation links modules at the **AST** level before `compile_full`, so bytecode relocation is not
  needed. Each non-root module's top-level statements run inside a synthetic global wrapper function
  `__bs_mod_init_{ti}(dep_0, ...)` returning a `MapLit` of its top-level `let`/`const`/`fn` names. Module
  `fn`s are nested closure units inside their wrapper, so they naturally capture module top-level locals
  and imported `alias` bindings by value and see sibling module functions. Root main prelude calls every
  wrapper once in DFS post-order (dependencies before dependents), caches each export map in local
  `__bs_mod_exp_{ti}` slots, and binds root `alias` locals before root user statements. Canonical `mf.path`
  deduplication and DFS state ensure each module runs **once per script run** (separate `Engine.run` calls on
  the same `Script` execute the prelude again, i.e. once per run).
- DFS cycle detection tracks visiting state and path stack (dependency depth cap 64, module count cap 256).
  Loader failures, cycles, duplicate aliases, reserved `__bs_` names, top-level `return` inside imported
  modules and syntax/compile errors carry `ScriptError.file`, line, column and `source_text`. `FnInfo.file`
  (`FnUnit.file` propagated to child units) and `TraceFrame.file` let `attach_trace` and `ScriptError.display()`
  show `file:line:col` headers and per-file trace positions. Parser stores top-level `ImportDecl` records in
  `Ast.imports` and rejects nested `import` statements with a positioned error.

### CLI, REPL, teaching errors and install

- CLI host natives live in `cli/natives.blood` behind `Host.Cli(script_args)` (`needs` std services; CLI
  `caps` extended to `[.Fs, .Env, .Stdio, .Clock, .Process, .Random]`), invoked via `Engine.run_with_host`.
  `exit(n)` fails with `ScriptError.exit_code = .Some(n)`; `drive_vm_host` (shared by `run_with_host` and new
  `Engine.run_scope_with_host`) and VM error unwind treat `exit_code` and host `limit_error` as non-catchable.
  `run(cmd)` runs `std.sys.shell_command(cmd)` and returns `#{stdout, stderr, code, ok}` (non-zero exit is a
  normal map, spawn I/O error is a catchable script error). `input()` uses `Stdio.read_in_max(1)` one byte at
  a time so it never over-consumes following stdin lines and returns `()` at clean EOF. `random(n)` draws a
  uniform integer in `0..n` by rejection sampling from `std.sys.Random.bytes(8)`; `rand_float()` gives `[0,1)`.
  CLI `now()` returns wall-clock epoch seconds as `Float`. I/O errors become positioned catchable script
  errors via `Host` error handling and `vm.resume_host_err`.
- `ModuleLoader` for CLI (`CliModuleFiles`) resolves relative to importing file directory and canonicalizes
  via `std.sys.Fs.resolve`. CLI compiles files/stdin/`-e` through `e.compile_modules` and runs through
  `run_with_host`. CLI modes: `bloodscript script.bs a b c` (`args()` returns args after file, no auto-print
  of script result), `bloodscript -e EXPR` (auto-prints non-unit result; `--max-*` flags also parse after
  `-e`), `bloodscript -` (whole stdin script with script args), `bloodscript` (REPL), `--check` (compile and
  resolve modules only, exit 0/1), `--version` (`bloodscript 0.6.0`), `--help`. Exit codes: 0 success (or
  `exit(n)` code modulo 256), 1 script/compile/IO error, 2 bad CLI option usage. Shebang `#!` first line runs
  both via interpreter and directly as an executable via `/usr/bin/env bloodscript`. `make install` builds
  `--release` and installs `~/.local/bin/bloodscript`.
- REPL (`cli/repl.blood`) uses a persistent `Scope` plus `run_scope_with_host`; `needs_more_input` scans
  strings, raw strings, line comments and bracket balance to read multi-line blocks/strings. It prints
  non-unit results to stdout, errors with source caret to stderr and continues, supports `:help`, `:vars`
  (sorted names with values) and `:quit`/`:q`, handles EOF cleanly (evaluating pending buffer once), and
  prints prompts only when stdin is a tty (`Stdio.is_tty(0)`) so piped stdin is deterministic and tested.
- Teaching errors (`src/teach.blood`): bounded Damerau-Levenshtein (`max_d` 1 for names <3 bytes else 2,
  deterministic tie-break by smallest string) sets `ScriptError.hint` for undefined variables, unknown
  functions, missing map fields and unknown methods on non-map receivers (HOF/builtin method names included).
  `format_error_with_source` prefers `err.source_text` over passed `src` so module error carets show the
  right file. `Scope` failed `compile_in_scope` rolls back provisional globals; `Scope.variable_names`
  and `Engine.run_scope_with_host` added in library.

## Status — Milestone 6 update (milestones 1–6 all delivered)

### Milestone 6 (language completeness, stdlib, modules, CLI, REPL, teaching errors, examples, docs): done

- All language items from milestone 6 are implemented and tested: `const` (visible inside functions, like
  global `fn`s), `for k, v in map`, `for c in string` (and `for i, x` / `for i, c`), `m.get(key, default)`
  null-safe map reading, leading-dot method chains on next line, `in` tests, string indexing/slicing and
  array slicing with exact range error positions, string `<` comparisons, raw backtick strings and multi-line
  strings, hex/binary/`1_000` literals, bitwise ops and compound bit assignments, and labelled
  `break`/`continue` (with label values). Nothing from the milestone 6 language list was left out.
- Full built-in set delivered and step-charged (string, array, map, number, `format`, JSON). `len` on strings
  counts characters; maps use string keys in a sorted hash-free B+ tree (`ScriptMap`).
- Modules via `ModuleLoader` (`compile_modules`, `run_modules`) with file/line/column errors, cycle and
  missing-module errors, nested relative loader resolution and run-once-per-script-run semantics; CLI file
  loader and `examples/scripts/17_modules_demo.bs` with nested relative module imports tested on real FS.
- CLI natives all present (`print`, `eprint`, `input`, `args`, `env`, `exit`, `read_file`, `write_file`,
  `append_file`, `list_dir`, `exists`, `make_dir`, `remove_file`, `run`, `now`, `sleep`, `random` plus
  `rand_float`). All CLI invocation modes, shebang execution, stdin `-`, exit codes, `--check`, `--version`,
  `--help` verified by unit tests and `scripts/cli_integration.py` run in parallel in `make check`.
- REPL with persistent `Scope`, multi-line reading, result printing, error survival, `:help`, `:quit`, `:vars`,
  tested with piped stdin both in unit tests and subprocess integration tests.
- Teaching errors: source line with caret (`format_error_with_source`) and did-you-mean hints for variables,
  functions, methods and map fields, printed by the CLI and unit-tested with exact strings.
- **34 example programs** under `examples/scripts/` (exceeds the minimum 25) covering text processing, CSV and
  JSON reports, business rules, civil date math, expression and CSV parsers, Monte Carlo and Game of Life
  simulations, BFS and Dijkstra graph algorithms, knapsack and edit-distance/LCS dynamic programming, a
  bytecode interpreter, two text games driven by scripted stdin, modules, files and processes, closures,
  `match`, bit operations, JSON config merge, RPN calculator, Hanoi recursion and error recovery.
  **Expected outputs were derived independently in Python** (`scripts/derive_examples.py`: Python `datetime`,
  `csv`, `json`, `heapq`, `ast`, `subprocess`, `Decimal` and pure Python reference algorithms — never calling
  bloodscript). `scripts/verify_examples.py` runs all 34 via the built CLI and asserts exact byte-for-byte
  stdout equality and exit code 0 inside `make check`.
- Docs delivered: one-screen `README.md` with Apache-2.0 license note, install/embed/run steps; `docs/tutorial.md`,
  `docs/language.md` (complete reference with EBNF grammar), `docs/stdlib.md`, updated `docs/security.md` and
  `docs/embedding.md` (including exact Git `Dep` manifest and `blood pkg add` command). `scripts/check_docs.py`
  compiles and tests all **12** `blood` blocks (`docs/embedding.md` + `README.md`), executes all **19** `bs`
  blocks paired with `out` blocks asserting exact stdout and exit code 0, and runs all **3** `sh` blocks
  against the built CLI asserting exact output; it runs in `make check`.
- **License: Apache-2.0** — decided and committed in `LICENSE`. No open license question remains.
- `make install` builds release CLI and installs `~/.local/bin/bloodscript`; tested `bloodscript --version` and
  direct execution of a `#!/usr/bin/env bloodscript` script through `PATH`.

### Benchmarks after milestone 6

Exact command: `blood bench --samples 11 --warmup-ms 80 --min-ms 150` (full `bench/` package, `-O3`):

| Benchmark | bloodscript median ns | pkg/lua median ns | bloodscript / lua |
|---|---:|---:|---:|
| `fib12` (recursive calls) | 123,594 | 82,099 | 1.51x |
| `loop_20k` (counting loop) | 960,688 | 1,523,747 | 0.63x |
| `array_build_3000` | 525,092 | 951,656 | 0.55x |
| `array_iter_1500` | 764,928 | 525,670 | 1.46x |
| `nested_store_10k` | 4,640,313 | 4,570,819 | 1.02x |

- `fib12` history: pre-Part-1 milestone-6 round-6 regression measurement ~211.9–256.5 µs (~2.5–2.7x Lua per
  reviewer; our recorded `blood bench` 108,524 ns vs Lua 80,593 ns = **1.35x** in the dedicated Part 1 run,
  recorded in the Part 1 section above); full-suite `blood bench` above measured **123,594 ns vs Lua 82,099 ns
  (1.51x)** after adding M6 language/stdlib work. Step ceilings in `src/m5_cost_tests.blood` still pass.

### Remaining deliberate tradeoffs and design boundaries (updated round 9)

Former round-9 limits now closed: top-level `fn`s sharing live top-level `let` variables (item 1), map
insert/remove scaling on sorted `Vec` (item 2), nested `/* ... */` block comments (item 3) and `<<=`/`>>=`
plus compound operator positions (item 4). Remaining deliberate tradeoffs are:

- Maps (`ScriptMap` B+ tree) do insert/remove/`m[k] = v`/`m[k] += 1` in `O(log n)` real work and steps with
  bounded leaf shifts; copying, equality, display and materializing `keys()`/`values()`/`entries()`/`for`
  snapshots remain linear in entries and charged linearly. `Val.Obj` now carries `ScriptMap` (breaking
  payload-type change documented with migration API in `docs/embedding.md`; `Call.map` still returns a
  `Vec<MapField>` snapshot and `Call.script_map` returns `ScriptMap`). Map keys are strings only.
- Live top-level variables: closures and nested `fn`s still capture by value at creation (documented
  contrast). Reading a top variable before its `let` runs is a catchable runtime error; plain assignment
  `x = v` sets it. `Scope` uncaught chunk/`call_in_scope` errors discard that call's uncommitted global
  writes (matching previous `Scope` runs); errors caught inside script keep assignments.
- Higher-order methods iterate snapshot copies and leave their input array unchanged. Native/user
  `x.f(y)` method sugar passes the receiver by value (handle methods additionally require a registered
  native with matching `argc + 1` arity).
- `import` is top-level only (static module graph resolved at compile time); modules run once per script
  run, not cached across separate `Engine.run` invocations of the same `Script`. Module export maps are
  snapshots of values (module `fn` values inside them still operate on live module variables).
- `group_by` requires a callback returning string keys (maps have string keys only). `flatten` is one-level
  and keeps non-array scalars rather than rejecting them (documented in `docs/stdlib.md`).
- `json_parse` error line/col fields are relative to the JSON input string (with script call position in
  the VM trace frame); documented in `docs/stdlib.md`. `<<=`/`>>=` included; block comments `/* ... */`
  included and nested. Comment markers inside strings or `//` comments remain plain text.
- No GitHub Actions CI workflow is added (still no guaranteed hermetic Blood 0.0.25 installer on hosted CI
  runners); `make check` is the self-contained local gate script (`scripts/check.sh`).

## Milestone 6 review fixes (round 7)

- Lexical free-variable analysis rewritten (`compute_free_names_for_unit`, `uf_stmts`, `uf_expr`): proper
  lexical scopes for every binder (`let`, `const`, `for` variables, `catch (e)` variable, match arm binding
  in guard+body, closure parameters, block-predeclared nested `fn` names, named fn self-name), multiset
  `bound` counts for shadowing, declaration order respected (`let`/`const` bind after initializer), and
  child units contribute their computed `captures` filtered by the enclosing scope's `bound` names at the
  child creation site. Computed bottom-up over units (child indices exceed parent indices) and replaces
  unfiltered upward capture propagation. Property test in `src/m7_capture_tests.blood` compares 400 random
  nested-binder programs against an independent arena-tree reference evaluator (`rg_eval`).

- Module errors: `ModuleFile.display` (defaults to `path`) separates user-facing display path from canonical
  dedupe `path`. CLI loader supplies clean cwd-relative display paths and root `importer_name` is user-typed
  `path` (no absolute canonical path in displayed errors). Unit metadata validation errors tag `units[ui].file`,
  and `compile_modules` never substitutes main script `src` for a module error's `source_text`. Missing script
  files on the CLI print a clear stderr message naming the file and exit 1.

- Built-in name shadowing (item 6 rule change): `is_builtin_name_reserved` no longer rejects user `fn`
  names. `compile_free_call` checks local bindings / user global fns / natives (`lookup_local`,
  `sigs_by_name`, `native_by_name`, `fn_by_name`) before HOF and built-in dispatch. `compile_method_call`
  keeps HOF/built-in methods first, so method calls on receivers that have them are unaffected. `fn sum`
  now compiles in scripts and modules without errors.

- Match arm bodies and control expressions: `parse_match_after_kw` checks `looks_like_closure_from` so
  closure literals are arm expressions while non-closure `{ ... }` stays an arm statement block. Shared
  `parse_control_after_kw` parses `throw`, `return`, `break`, `continue` in both statement and primary
  expression position (expression wrapper is a single-statement block; unreachable trailing unit never
  executes after transfer). Unit coalescing `??` lexed as `Coalesce`, `ExprKind.Coalesce`, right-associative
  below `||`; lowered to slot temporary + `Eq` against `()` + `JumpIfFalse`/`Jump` (lhs evaluated once).

- Labels: `outer: for ...` bare identifier labels supported alongside `'outer:` on `for`/`while`/`loop`;
  `continue outer` and `break outer [value]` resolve active labels via `Parser.label_names` stack (so a
  non-label variable `break n` remains a value break). Innermost matching label wins.

- Module `.bs` fallback: `load_module_candidates` in `src/module.blood` tries the exact import path first
  and then `path + ".bs"` when path lacks `.bs`; failure message lists both tried request paths and both
  loader error details. CLI loader error names clean and resolved tried file path.

- Native range arities: `Native`/`NativeInfo` `max_arity` field (`0` = fixed exact `arity`). Added
  `Engine.register_range` and `Engine.register_host_range` (inclusive `min_arity..max_arity`, checked at
  compile time with message `expected MIN..MAX, got N` and included in registry fingerprint; fixed
  `register`/`register_host` resets `max_arity` to 0). `RegisteredItem.max_arity` reports effective maximum.
- CLI `print` arity 0..64 prints arguments separated by single spaces plus newline; `input` arity 0..1
  writes optional prompt string to stdout without newline before reading line; `run` arity 1..2: 1 arg
  shell command string (legacy), 2 args direct program + string array via `std.sys.command`/`std.sys.arg`
  with no shell (errors on non-array/non-string args).

- Unicode string escapes: `scan_string` supports `\u{1..6 hex digits}` for Unicode scalar values (rejects
  empty/non-hex/>6 digits/unterminated braces, surrogates and > U+10FFFF) with errors at the backslash
  line/col; advances source col by ASCII char count of the escape sequence.

- Method lookup errors: `PlaceStep.Method` and `Op.LoadMethodField` used by method fallback lookup;
  `method_get_value` returns existing map fields as before, and on missing method names reports
  `"array has no method 'x'"` / `"string has no method 'x'"` / `"map has no method 'x'"` (type label via
  `method_type_label`) with `hint` suggestion (`did_you_mean_for` over method names, or map keys then
  method names). Plain field access errors are unchanged. `display()` and `format_error_with_source`
  now print `hint` before stack trace frames.

- Round-7 docs & examples: `docs/stdlib.md` gained a full table for every CLI host native (exact arity
  range, result shape, error strings and catchability). `docs/tutorial.md` reviewed for beginners:
  `push` returns unit warning, map insert/missing rules, closure capture-by-value limitation, user `sum`
  shadowing, bare labels, `??` and expression control keywords, `\u{...}` escapes, CLI native `run` 2-arg
  no-shell form, and a runnable `sh`+`out` multi-file module example (extensionless import). Added three
  new examples (`31_closure_factories.bs`, `32_user_defined_sum.bs`, `33_labelled_loops.bs`) with `.out`
  files derived independently in Python, bringing total golden examples to 33. `check_docs.py` now also
  runs every `sh`+`out` shell block via `bash -c` with built CLI on PATH (`sh` tag reserved for tested
  runnable blocks; non-run prose commands tagged `text`).

### Round-7 benchmark rerun (`fib12` against `pkg/lua`)

Command: `blood bench -k fib12 --samples 41 --warmup-ms 200 --min-ms 300` (and confirmation pass with
`--samples 51`). Host load average during these runs was 20–26 from unrelated jobs on the shared machine,
inflating absolute ns for both runtimes vs quiet-room runs and widening p95 tails; the bloodscript-to-Lua
ratio in the same harness is the target metric:

| Pass | bloodscript median ns | pkg/lua median ns | ratio (blood / lua) |
|---|---:|---:|---:|
| Focused pass 1 (`--samples 41`) | 223,248 | 202,456 | **1.10x** |
| Focused pass 2 (`--samples 51`) | 443,408 | 356,443 | **1.24x** |

Both focused passes meet the target `fib12` <= 1.5x of `pkg/lua`. For reference, pre-round-7 quiet-host
numbers were 123,594 ns vs 82,099 ns (`1.51x` full suite) and 108,524 ns vs 80,593 ns (`1.35x` dedicated).

## Final review batch (round 7 follow-up)

- Import error paths and cycle chains: DFS stack now stores canonical paths (`cp`) for matching with
  `disp_by_canon` map for clean display names, while loaders receive the clean display path (`from_disp`)
  as `importer` so nested `ModuleFile.display` paths remain cwd-relative (or user-typed) rather than
  becoming absolute from canonical importer paths. Cycle message prints full chain
  `a.bs -> b.bs -> a.bs`. Missing-module messages are concise and exact: `module 'path' not found, tried
  path and path.bs` (or `module 'path.bs' not found`), positioned at import string with importer in error
  `file` and no repeated prefixes.

- Lexer guidance errors: `"""` fails at first quote with "use backticks (`...`) for multi-line strings, not
  triple quotes"; adjacent `**` fails at first star with "operator '**' is not supported; use pow(a, b)".
  Removed the 6 round-7 `needless_clone` lint advice instances (compiler and capture tests).

### Round-8 follow-up notes

- Replaced the four wall-clock test assertions in `src/p3_step_charges_tests.blood` and
  `src/part1_ast_params_tests.blood` with deterministic step-limit, work-growth (2k vs 4k ratios) and exact
  cap-position checks; removed wall-clock pass/fail checks from `scripts/hostile_smoke.py` (subprocess
  timeouts remain generous hang guards only).
- Module cycle and nested syntax errors now use clean relative/user-typed display paths and print the full
  cycle chain; missing-module messages list each tried path once. Lexer gives targeted hints for triple-quote
  strings and `**`. Cleaned stale deferral notes above and added the project website link to `README.md`.

### Load-independent comparison with `pkg/lua`

Measured by instructions per iteration (`blood bench --hw --samples 9 --warmup-ms 30 --min-ms 50`), because
wall time on a busy host varied too much to trust (`fib12` measured 1.50x and 2.09x in two runs). Both runs
gave the same instruction ratios. `pkg/lua` is the Lua interpreter written in Blood, not the C one.

| Benchmark | bloodscript / `pkg/lua` instructions |
|---|---|
| `array_build_3000` | 0.47x |
| `loop_20k` | 0.81x |
| `nested_store_10k` | 0.98x |
| `fib12` (recursive calls) | 1.20x |
| `array_iter_1500` | 1.35x |

Instructions are not time: the least loaded of the two runs had `fib12` at 1.50x and `array_iter_1500` at 1.63x by wall time.

### Round 9 item 3 (block comments): done

- `/* ... */` block comments nest to arbitrary depth via an explicit `u64` depth counter in
  `scan_block_comment` (no host recursion). Allowed wherever whitespace is allowed, including inside
  `${ ... }` interpolation holes (`find_interp_end` also skips block comments so `}` inside a comment does
  not close the hole, and reports unterminated block comments at the opening outer `/*`).
- A newline inside a block comment emits one `.Newline` token (span of first newline in comment), so it
  separates statements like a plain newline. Unterminated `/*` fails with `unterminated block comment`
  at the outer opening `/*` line/col. Markers inside strings and `//` comments are plain text.
- REPL `needs_more_input` tracks nested block comment depth iteratively (ignoring strings/brackets inside
  comments) so piped and interactive REPL wait for the closing `*/` and report unterminated comments at EOF.

### Round 9 item 4 (`<<=` and `>>=`, compound operator spans): done

- Added `TokenKind.ShlEq` and `ShlEq` (`<<=`, `>>=`), lexed before `<<`/`>>`, parsed in `parse_assign` to
  `BinOp.Shl` / `BinOp.Shr` and lowered by the existing compound path (`LocalBinInt`, `LocalCompound` or
  `LoadPlaceKeep` -> bin op -> `StorePlace`), so index expressions are evaluated once and shift range
  (`0..63`) and bitwise integer type errors are identical to plain `<<` / `>>`. `&=`, `|=`, `^=` already existed.
- Statement-position compound assignments previously used the statement start span while tail-position
  ones used the operator span; `compile_stmt` now passes `ast.exprs[e].span` (the operator token span) to
  `compile_assign_inner` so both point at the operator. Shift left wraps 64-bit bits and `>>` is arithmetic
  sign-extending shift per Decision bitwise rules.

### Round 9 item 2 (maps scale: B+ tree `ScriptMap`): done

- Replaced sorted `Vec<MapField>` in `Val.Obj` with `pub struct ScriptMap` in `src/script_map.blood`: a
  hash-free B+ tree in a flat node arena (`nodes: Vec<BNode>` with `u64` child indices, `free` index list
  reused before appending new nodes so churn does not grow arena unboundedly). Leaves hold at most 32 sorted
  unique entries; non-root leaves/internal nodes hold at least 16 entries/children. Insert splits 33-entry
  leaves into 16+17 and propagates splits bottom-up iteratively; remove borrows from a sibling above min or
  merges and promotes single-child roots, refreshing separator keys/counts/min_key bottom-up. `map_invariants_ok`
  verifies all invariants and is checked across randomized model comparisons (random, ascending, descending,
  delete-heavy, 100,000-entry churn and 25 arena drain/rebuild cycles).
- Step pricing: `map_btree_step_cost(n, key_len)` is `O(log n)` probes with no `fs.len()/64` linear term;
  `B_INSERT`/`B_REMOVE` map costs and `place_store_delta` map insert/found extra steps use it. `op_make_map`
  literal build charges per-entry `O(log n)` insert cost instead of the old quadratic `fields.len()` sum.
  Logical `val_mem` formula is unchanged so `slot_bytes` deltas and `recount_mem() == memory_used()` stay exact.
- Public embedder API: `ScriptMap.new`, `map_of`/`ScriptMap.of`, `m.len`, `m.is_empty`, `m.get`, `m.contains`,
  `m.set`, `m.insert -> Option<Val>`, `m.remove -> Option<Val>`, `m.keys`, `m.values`, `m.entries` (sorted
  snapshots). `Call.map` still returns `Option<Vec<MapField>>` via `entries()`; added `Call.script_map`.
  `map_search`/`map_get_cloned`/`map_set_in_place` slice helpers remain for `Engine.consts` and `bench`.
- Updated round-8 review asserts that assumed superlinear shift pricing: `p3` map growth now asserts
  `r4.steps` in `[2x, 3x)` of `r2.steps` (B+ tree `O(log n)` insert), and the 40-insert budget test asserts
  5k vs 50k map insert-batch steps within `2x + 200` (replaces `> 2_500` shift minimum). Added 10k vs 100k
  map scaling tests for insert, `m[k]=v`, remove, overwrite and `m[k]+=1` in three insertion orders.
- Hot path lookup uses allocation-free `bt_lookup` (no path Vecs on reads) so place reads/stores avoid
  `BtFind` allocations; `blood bench --hw` shows `nested_store_10k` instruction ratio ~1.03x vs pre-B-tree
  baseline (within 5%), other benchmarks ~1.00x.

### Round 9 item 1 (top-level functions see top-level variables live): done

- Storage: `Script.top_names: Vec<str>` maps global top-slot index `tidx` to variable name for error messages;
  `Vm` holds parallel `top_vals: Vec<Val>`, `top_set: Vec<bool>` (set flags distinguishing unset from a real
  `let x = ()`) and `top_bytes: Vec<u64>` caches. `TOP_SLOT_FLAG` (`2^62`) encodes top-slot operands on existing
  slot ops (`LoadLocal`, `StoreLocal`, `MoveLocal`, `LocalBinInt`, `LocalCompound`, `PushLocalBinInt`,
  `LocalCmpJump`) with inline Int fast paths so top variables keep slot-superinstruction speed, while
  `PlaceSpec.root_top` lets all place ops (`LoadPlace`, `LoadPlaceKeep`, `StorePlace`, `CallBuiltinPlace`)
  read/write `top_vals` roots directly without cloning root containers (including a direct top-array
  `B_PUSH` fast path). Loads/places short-circuit `top_set` checks inline and fail on cold path with catchable
  `variable 'x' is used before it is set` at the instruction span when unset.
- Compiler (`compile.blood`): `FnUnit` gains `module_root` and `live_tops`. `compute_unit_top_maps` maps
  direct root `.Let` statements of `<main>` and each module wrapper body to distinct `tidx` slots and maps
  live units (`<main>`, module wrappers, `is_global` fns, `live_tops` module fns) to their live name->tidx maps
  (`Scope` maps `init_names`/`init_slots` into shared slots). Only root `.Let` statements emit `StoreTop`;
  block/loop/function `let` stays local (`declare_local`). Name lookup checks `lookup_local` first (params,
  captures and locals shadow), then `c.top_names`. Top variables never use `MoveLocal`. Root top `.Let` count
  is capped by `max_slots` with the same `too many local slots` cap message. Captures of `live_tops` units
  filter out top `let` names; non-live closures/nested fns keep them in `captures` and resolve capture sources
  through `capture_src_slot` (encoded `LoadLocal` + raw temp `StoreLocal` for top sources). Nested named fn bare
  calls that depend on a top-captured name invoke the local closure value (`CallValue`) so they keep
  creation-time captured values. Move-on-last-use (`MoveLocal`) is disabled in units with child units to fix
  an uncovered pre-existing bug where `MoveLocal` emptied a local before a later closure captured it.
- Modules: module top-level `fn`s compile as `live_tops` closure units in their wrapper with 0 top captures
  and module-specific `top_names`; wrapper direct `.Let` (including import bindings) store to module `tidx`
  slots so sibling module fns share module live variables, disjoint from importer and other modules, running
  once per script run (module wrappers called once in prelude). Export map `#{...}` remains a snapshot value
  map holding value copies and `FnValue` handles that read live module slots when called.
- Scope and host calls: `Scope` keeps persistent `top_set` alongside `slots`; `load_top_state` loads `Scope`
  values/flags into `vm.top_vals` before running and `out_top_vals`/`out_top_set` (captured on `.Done` before
  top memory release) write back on normal completion. Uncaught chunk/`call_in_scope` errors leave `Scope`
  unchanged (pre-run values), matching previous `Scope` behavior; errors caught inside script keep assignments.
  `Engine.call`/`call_val` without Scope load all-unset tops on fresh VMs (so reading top `let` gives the
  catchable unset error, never a trap). Added `Engine.call_in_scope` and `Engine.call_val_in_scope`.
- Memory accounting: `top_bytes` tracked on every `StoreTop` and top-root place/builtin write (exact `val_mem`
  deltas); `recount_mem` includes `top_vals`; on `.Done` `finish_tops_done` snapshots Scope output if needed and
  releases all top bytes so `memory_used() == 0` and `recount_mem() == memory_used()` after every run exit.
- Reentrancy defined as in `docs/language.md` (index expressions once; `a[f()] = v` indices+RHS before store
  onto current root; compound reads current leaf before RHS then stores into current root; method args before
  receiver update; `for`/HOF iterate snapshots; try/catch never rolls back top assignments; throw/error inside
  `f` leaves variable valid and never traps). Tests cover all listed traps, HostCall resume and random-budget
  slices with `recount_mem` checks at every yield/HostCall, 500-seed reference-model property test (`tg_` in
  `src/m7_capture_tests.blood`) comparing independent lexical/shadowing/snapshot evaluator, module sharing and
  per-run independence, Scope semantics, REPL live sharing, move/capture non-regression.
- Fuzz seeds extended with live top-variable + closure/block-comment/shift seeds in `src/m5_fuzz_tests.blood`.

### Round 9 final example, fuzz extensions and `blood bench --hw` instruction check

- Golden example `examples/scripts/34_live_maps_comments_shifts.bs` uses all four round-9 items together
  (live top variables shared across fns with closure snapshot contrast, 30,000-entry B-tree map build /
  compound updates / `m[k] += 1` / remove / sorted `keys()`, nested block comments including newline
  statement separation and `}` inside `${}` interpolation, and `<<=`/`>>=` on variables and nested map
  places). Expected output is derived independently in Python in `scripts/derive_examples.py`
  (pure Python dict/arithmetic model, never invokes bloodscript) and verified byte-exact by
  `scripts/verify_examples.py` (all 34 golden examples pass). Total golden examples: **34**.
- Fuzz `token_pool` extended with `/*`, `*/`, nested comment runs, `<<=`, `>>=` and unterminated `/*\n`;
  `fuzz_seed_scripts` extended with nested block comments, block-comment newlines, interpolation comments,
  live top variables with closures/shifts/unset-read try-catch, and 500-entry map insert/remove churn.
- Instruction-count gate: no wall-clock timing benchmarks were run and no new timing numbers recorded.
  Command used for both baseline and final runs (baseline saved before round-9 edits):
  `blood bench --hw --samples 21 --warmup-ms 50 --min-ms 50 --json`. Two final runs agreed to within 0.001%.
  Every benchmark's `instr_per_iter` before/after ratio is <= 1.05 (maximum 1.0458):

| Benchmark (`bloodscript_bench.*`) | before instr/iter | after instr/iter | after/before |
|---|---:|---:|---:|
| `bench_bs_array_build_3000` | 4,147,815 | 4,187,935 | 1.0097x |
| `bench_bs_array_iter_1500` | 6,778,493 | 6,912,849 | 1.0198x |
| `bench_bs_fib12` | 1,105,601 | 1,125,139 | 1.0177x |
| `bench_bs_local_handoff_64` | 2,815,230 | 2,850,893 | 1.0127x |
| `bench_bs_loop_20k` | 9,125,712 | 9,506,355 | 1.0417x |
| `bench_bs_nested_store_10k` | 45,217,961 | 47,289,273 | 1.0458x |
| `bench_map_sorted_vec_contains_256` | 36,252 | 36,411 | 1.0044x |
| `bench_map_secure_map_contains_256` | 12,282 | 12,282 | 1.0000x |

  (`bench_lua_*` ratios to their own baseline are all 1.0000x except `fib12` 0.9991x.)
  bloodscript/`pkg/lua` `instr_per_iter` ratios before -> after (same `--hw` runs):
  `array_build_3000` 0.4702 -> **0.4747**; `array_iter_1500` 1.3484 -> **1.3750**; `fib12` 1.1946 -> **1.2168**
  (1.2167 on repeat run); `loop_20k` 0.8116 -> **0.8454**; `nested_store_10k` 0.9784 -> **1.0232**.
  All 34 golden examples pass `verify_examples` and all doc code blocks (12 `blood`, 19 `bs`+`out`, 3 `sh`+`out`)
  pass `check_docs.py` inside `make check`.

### Round 10 item 2 (error report file/source/trace names): done

- 2a: global `fn` units with no parent file now inherit `main_file` in `compile_full` (previously only units
  with valid `parent_unit` inherited, leaving main top-level `fn`s with empty `FnInfo.file`), and `attach_trace`
  falls back to `e.file` for any frame whose `tfile` is empty. Header and all trace lines use `file:line:col`.
- 2b: `Scope` stores `sources: Vec<SourceFile>` and passes a unique chunk label `"<scope:N>"` as `main_file` to
  `compile_full`, accumulating `SourceFile { name: chunk_name, text: chunk_src }` in `Script.sources`.
  Functions from earlier chunks keep their defining chunk's `file`, so `attach_trace` sets `source_text` to
  the defining chunk's source and `format_error_with_source` renders that line with the correct caret.
  Uncaught current-chunk errors render their own chunk. Verified exact caret column and piped REPL output.
- 2c: `attach_trace` maps wrapper names `__bs_mod_init_*` through `public_fn_label` to `<module ${file}>` (or
  `<module>` fallback), `arity_msg` also sanitizes via `public_fn_label`, unset internal top names use a
  generic message, and `Scope.variable_names` (used by `:vars`) filters `__bs_` names. `type_of`/`to_string`
  outputs and traces tested to contain no `__bs_`. Regression tests in `src/r10_err_report_tests.blood` and
  `scripts/cli_integration.py` (verified failing before the fix).

### Round 10 item 1 (map representation and memory accounting fix): done

- Root causes fixed:
  1. Old free-list arena nodes and node `Vec` spare capacity were cloned and retained after removals
     (`val_mem` formula ignored node overhead). Removed nodes are now compacted out of the arena on every
     `remove`, and `Small` maps are one plain sorted `Vec<MapField>` (`SmallMap { items, bytes }`, 32-byte
     struct + bytes; `ScriptMap` fits in <= 64 B so `Val` stays 72 B). Empty maps allocate zero heap and
     convert to `Small` when a tree shrinks to `<= 32` entries (or 0).
  2. `val_mem` now covers node/item buffer lengths and string heap costs via cached `bytes` maintained on
     every map mutation. Because cached `bytes` uses `len` rather than `cap()`, `.clone()` is exact without
     recomputation and `map_invariants_ok` audits `bytes` against `tree_expected_bytes`/`small_map_calc`.
  3. VM place paths (`place_take_plain`/`place_put_taken` for method receivers, single-pass
     `map_apply_store_step` for direct stores) update cached map bytes by exact deltas and never walk a
     whole receiver container (`val_mem` on whole arrays during `place_take`/`place_store` had caused O(n)
     work per push in general method calls). Stack push fast path reuses the top operand slot in place.
- Deterministic `std.perf.heap_bytes()` tests in `src/r10_map_mem_tests.blood` and layout/fill tests in
  `src/r10_map_struct_tests.blood`: empty, 1, 17, 33, 200, 10,000 entries; ascending, descending, permuted;
  emptied; emptied (and half-removed) then copied; arrays after pops/`remove(0)` then copied, strings,
  closures, top-level variables, mixed nested stores with caught errors (`map_invariants_ok` deep and
  `recount_mem == memory_used`). Verified that the three memory-ratio tests fail on pre-fix commit
  `7add3a6` (empty map clone allocated 392 bytes pre-fix vs 0 after; normal maps were 160-195% of `val_mem`
  vs 50-92% after; emptied map failed ratio/compaction checks).
- Measured before/after RSS loops and compact heap ratios: see `docs/security.md` table (emptied-map loop
  28.2x -> 1.45x, empty-map loop 8.4x -> 1.45x, 1-key map loop 8.0x -> 2.72x, ascending map 6.0x -> 2.61x;
  array/string loops unchanged at ~2.4-2.8x). Worst observed factor real RSS / budget is ~2.8x, documented
  with `max_memory ~ R/3` sizing guidance.
- Instruction gate (`blood bench --hw --samples 21 --warmup-ms 50 --min-ms 50 --json`; no wall-clock
  benchmark numbers recorded): every `bench/` benchmark is within +5% of `9cae0d9` (worst +1.34%):

| Benchmark (`bloodscript_bench.*`) | `9cae0d9` instr/iter | round-10 instr/iter | ratio vs `9cae0d9` |
|---|---:|---:|---:|
| `bench_bs_array_build_3000` | 4,147,815 | 3,524,266 | 0.8497x (-15.03%) |
| `bench_bs_array_iter_1500` | 6,778,493 | 6,477,943 | 0.9557x (-4.43%) |
| `bench_bs_fib12` | 1,105,601 | 1,108,765 | 1.0029x (+0.29%) |
| `bench_bs_local_handoff_64` | 2,815,230 | 2,406,252 | 0.8547x (-14.53%) |
| `bench_bs_loop_20k` | 9,125,712 | 9,226,407 | 1.0110x (+1.10%) |
| `bench_bs_nested_store_10k` | 45,217,960 | 45,629,876 | 1.0091x (+0.91%) |
| `bench_map_secure_map_contains_256` | 12,282 | 12,282 | 1.0000x (0.00%) |
| `bench_map_sorted_vec_contains_256` | 36,252 | 36,736 | 1.0134x (+1.34%) |

  bloodscript / `pkg/lua` `instr_per_iter` ratios at `9cae0d9` -> round 10: `array_build` 0.4702 -> **0.4011**,
  `array_iter` 1.3484 -> **1.2931**, `fib12` 1.1946 -> **1.1981**, `loop_20k` 0.8116 -> **0.8205**,
  `nested_store` 0.9784 -> **0.9841**.


## Status — regex, dates and path natives

- `regex_match`, `regex_find`, `regex_find_all`, `regex_replace`, `regex_split` over an automaton engine
  (`re_compile.blood`, `re_vm.blood`, `stdlib_regex.blood`): pattern at most 4,096 bytes, program at most
  10,000 instructions, 4 work units per step, budget taken from the script's remaining steps.
- `format_time`, `parse_time`, `time_parts`, `time_from_parts`: UTC, epoch seconds as int or float.
- CLI natives `is_dir`, `is_file`, `rename`, `cwd`, `path_join`, `path_dir`, `path_base`, `path_ext`,
  `path_normalize`. They are registered as yielding, so a script's own `fn` or variable of the same name wins.
- Arrays built by built-ins are allocated at their exact length; the worst observed RSS factor is about
  2.9x (`docs/security.md`), superseding the ~2.8x figure above.

Known gaps:

- Regex: no backreferences, lookaround, named groups or POSIX classes; `\d \w \s \b` and `(?i)` are ASCII.
- Regex memory checks are upper bounds, so a script close to `max_memory` can be refused early. When a
  replacement overflows its output limit the engine does not report its work; a fixed share is charged.
- Dates: UTC and numeric offsets only (no time zone names), years 0001 to 9999.
- The new CLI natives are free calls only. `cwd()` returns `"."` on the in-memory test filesystem, and
  `is_dir` / `is_file` on symlinks are not covered by tests.
- The 100,000-entry map test can exceed the default 30 s test timeout on a heavily loaded machine.
