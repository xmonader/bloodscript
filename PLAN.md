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
- **Moves on last use:** the compiler moves a local instead of copying it when it is not read again,
  because copying arrays is the main cost of value semantics.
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

Later: script modules, optional optimiser passes, `lsp`.

## Risks

- **Copy cost** is the largest unknown; nothing has been measured. Fallback: copy-on-write for large arrays.
- **Traps:** a Blood trap in the interpreter kills the host. All script arithmetic, indexing and
  string slicing must use checked forms; the fuzzing in milestone 5 checks this.
- **Map keys from untrusted input:** `std.Map` is open to hash flooding. Use `std.SecureMap` or a
  sorted vector; decide by benchmark in milestone 2.
- **Blood is pre-1.0** and breaks compatibility. Pin `toolchain: "0.0.25"`.

## Decisions made

1. Syntax is Blood-like, not Rhai-compatible.
2. Closures capture by value; there is no garbage collector.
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
   - NaN and comparisons: `< <= > >=` with a `NaN` operand are all `false` (IEEE). `==` and `!=` use strict
     value equality: types must match (`1 == 1.0` is `false`, `1 != 1.0` is `true`), `Float` uses IEEE `==`
     so `NaN == NaN` is `false` and `NaN != NaN` is `true`, and containers compare element-wise.
   - Float to int conversion (`to_int(x)` free function, and `x.to_int()` method) truncates toward zero,
     saturates to `i64` range (`±inf` become `i64` bounds) and maps `NaN` to `0` using Blood's `f64.to_i64()`,
     which never traps. `to_float` converts `i64` to `f64` and passes `f64` through.
4. Maps, places and value depth (milestone 2):
   - Map representation is a **sorted `Vec<MapField>`** kept ordered by key (`map_search` binary search).
     Lookup is `O(log n)` and insert/delete `O(n)`. It uses **no hashing at all**, so hash flooding from
     untrusted keys is impossible by construction and `SecureMap.new()`'s `std.sys.Random` requirement is
     avoided in a `caps: []` library (a hardcoded SipKey would be offline-attackable in a public library,
     and `now_ns()` seeding is unnecessary when there is no hash table). Keys iterate in sorted order, so
     `keys` and `values` are deterministic and aligned. Measured against `pkg/lua` tables below.
   - Indexing: `a[i]` on arrays requires an `i64` index in `0..a.len()`, else `index out of range` at the
     `[` span. `m.key` and `m["key"]` read map fields; a missing key is a `missing key '...'` script error
     at the field/index span. Indexing non-containers is a positioned script error.
   - Assignment to a place (`x`, `m.f`, `a[i]`, chains like `a.b[2].c`) mutates in place with
     `std.mem.replace` take-edit-put-back on each container along the path, moving `Vec` handles instead of
     cloning containers. Plain `=` and compound `+= -= *= /= %=` evaluate dynamic index expressions once,
     left-to-right, before the right-hand side. `=` on an existing field/index updates it; assigning to a
     missing map key or out-of-range array index is an error (use `insert` to add a map key). Reading a
     field, index, or variable yields a value copy; `let`, assignment and call arguments copy containers.
   - Value nesting depth is capped by `max_value_depth` (default 64, hard ceiling 512). Script array and map
     literals and stores check depth before constructing; native return values are checked at the VM
     boundary (`Vm.resume_host`). `val_eq` and `val_display` are depth-bounded, and Blood's own `clone` and
     drop of recursive enums are stackless.

## Status

### Milestone 1 (walking skeleton): done

Implemented in package `bloodscript` (`src/`, `caps: []`, toolchain `0.0.25` pinned in `workspace.blood`)
and workspace member `cli/` (`bloodscript_cli`). `spikes/embedding` is a workspace member and its tests
pass.

What works today:

- Pipeline: lexer with line/column spans and string escapes, parser producing an arena AST with spans and
  an enforced parser nesting limit, bytecode compiler resolving locals to slots and functions/natives
  to compile-time indices, and a stack VM with its own frame stack.
- Resumable VM core: `Vm.run` returns `VmExit` (`Done(Val)`, `HostCall(native_id, args, span)` or
  `Failed(ScriptError)`) and `Vm.resume_host` pushes the host result to continue execution. `Engine.run`
  drives this loop over registered `fn(mut C, mut Call)` natives.
- Public API: `Engine.create<C>()`, `e.register(name, arity, native)` (with `Call.int` / `Call.text`
  helpers that set `c.err`), `e.compile(src)?` (`Script`), `e.run(script, mut ctx)?` (`Val`, failing with
  `ScriptError { msg, line, col }`). Unknown functions and wrong arity fail in `compile`.
- Language: `i64`, `bool`, unit `()`, strings with escapes and `+` concatenation, `let`, assignment
  (`=` and compound forms, copy semantics), `if/else` expressions (including `else if` and bare `if`),
  `while`, `fn` with recursion and mutual recursion, calls, `return`, comparison, short-circuit `&&`/`||`,
  `!`, checked arithmetic, `//` comments, newline statements with optional `;`, last expression result.
- Limits and safety: step limit (`max_steps`, default 1,000,000), call-depth limit (`max_call_depth`,
  default 128) and parser nesting limit (`max_parse_depth`, default 256), all exposed on `e.limits`
  (all three on `e.limits`, applied by `e.run` and `e.compile` respectively). Infinite loops, infinite
  recursion and deep nesting end in positioned script errors, never Blood traps. Overflow, division by
  zero, `MIN / -1` and `MIN % -1` are script errors with operator line/column.
- CLI: runs a file or `-e EXPR`, prints non-unit results to stdout, errors to stderr, exit codes 0/1/2.

Known gaps (deferred by milestone plan, not bugs in milestone 1):

- `Val` has only `Unit`, `Int`, `Bool`, `Text`. Floats, arrays, maps, interpolation, `for`, methods and
  built-in string/array libraries are milestone 2.
- Closures, `match`, `loop`, `break`/`continue`, `throw`/`try`/`catch` and stack traces are milestones
  2–3. Runtime type errors and native `c.err` errors are uncatchable by the script in milestone 1.
- `Host` service API, handles, calling script functions from the host and persistent scopes are
  milestone 4. Memory, string-size and array-size limits and fuzzing are milestone 5; REPL and golden
  examples are milestone 6.
- Move-on-last-use is not implemented: `LoadLocal` clones values so value semantics hold without GC.
  Milestone 2 benchmarks decide whether to add it.
- Compiled `Script` native ids index the engine's registration list; register all natives before
  compiling and do not reorder them before running. Calling script functions by function value is not
  in v1.
