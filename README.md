# bloodscript

An embeddable, sandboxed scripting language for Blood programs (targeting Blood `0.0.25`, pure Blood,
`caps: []`, no FFI). `PLAN.md` is the specification, decisions, benchmark results and roadmap; this
repository delivers milestones 1, 2, 3 and 4 plus the review hardening fixes.

## Layout

- `package.blood`, `src/` — library package `bloodscript` (`src: "src"`, `caps: []`).
- `workspace.blood` — workspace grouping `.`, `cli`, `bench` and `spikes/embedding`, toolchain `0.0.25`.
- `cli/` — workspace member `bloodscript_cli` (entry `bloodscript_cli.main`) that runs scripts.
- `bench/` — workspace member `bloodscript_bench` with `blood bench` benchmarks against pure-Blood `pkg/lua`.
- `examples/embed/` — workspace member `example_orders`: order-rules embedding example (`blood run example_orders.main`).
- `docs/embedding.md` — full embedding guide; all 8 of its code blocks are extracted and run as compiled, tested code.

## Build, test and benchmark

With `~/.local/blood` on `PATH`:

```sh
blood check
blood lint
blood test
blood build bloodscript_cli.main -o .work/bloodscript
blood bench --samples 9 --warmup-ms 60 --min-ms 100
make check            # parallel gate + fuzz/seed sweeps + hostile CLI smoke + doc code-block tests
make fuzz             # larger --fuzz 500 and --seeds 500 sweeps
```

Sandbox rules and limit selection for untrusted scripts are documented in `docs/security.md`. The full
local hardening gate is `./scripts/check.sh` (also exposed as `make check`).

Run the CLI directly:

```sh
.work/bloodscript -e 'let s = 0; for x in [1, 2, 3, 4] { s += x }; s'
.work/bloodscript -e 'let a = [10, 20]; let m = #{ items: a }; m.items.push(30); m.items[2]'
.work/bloodscript -e 'let n = 7; "n=$n next=${n + 1}"'
.work/bloodscript path/to/script.bs
.work/bloodscript --max-steps 10000 -e 'while true {}'
```

The CLI prints non-unit results to stdout, errors to stderr with line, column and a bounded call stack
trace (`at NAME (line L, col C)`), and exits `0` on success, `1` on script/IO errors and `2` on bad CLI
arguments. `--max-steps N` and `--max-memory N` can appear before or after `-e` or the file path.
Unlike the library default (`max_steps` 1,000,000, `max_memory` 64 MiB for untrusted scripts), the CLI
defaults to **no step limit** (`max_steps = u64::MAX`) and a larger memory limit (256 MiB), because it runs
the user's own scripts. Pass `--max-steps` to bound runaway CPU loops and `--max-memory` to tighten memory.

## Embedding

From another package or namespace, qualify the public `bloodscript` names (Blood has no imports):

```blood
struct App { total: i64 }

fn charge(mut a: App, mut c: bloodscript.Call) {
    let .Some(n) = c.int(0) else { return }
    a.total += n
    c.ret = bloodscript.Val.Int(n)
}

fn run_it(src: str) -> bloodscript.Val fails { bloodscript.ScriptError } {
    let e = bloodscript.Engine.create<App>()
    e.register("charge", 1, charge)
    let script = e.compile(src)?          // unknown functions / wrong arity fail here
    let app = App { total: 0 }
    e.run(script, mut app)                // -> bloodscript.Val
}
```

A native is a `fn(mut C, mut Call) -> ()`: arguments arrive in `c.args` (`c.int(i)`, `c.float(i)` and
`c.text(i)` read them and set `c.err` on a type mismatch), the return value goes in `c.ret` and a script
error goes in `c.err`. `Script` records a fingerprint of the engine's native names and arities at compile
time: `Engine.run` refuses a script on a different native registry or after new registrations (returns a
`native registry mismatch` error; fingerprint covers names, arities and native kind). Re-registering a name replaces its arity and function in place at its
existing index. Host return values are checked against string-length and value-nesting limits on entry.
Errors set in `c.err` (including `c.int`/`c.text` type errors) are catchable by script `try/catch` when the
script runs under `Engine.run`; sandbox limit errors (steps, memory, call depth, string/value size) are
never catchable.

More embedding APIs (full guide in `docs/embedding.md`):

- Install as a Git dependency: `blood pkg add github:xmonader/bloodscript --branch main` (a revision selector `--branch`/`--tag`/`--rev` is required by `blood pkg`; this writes `Dep { name: "bloodscript", source: .Git { url: "https://github.com/xmonader/bloodscript.git", branch: "main" } }`, then run `blood pkg lock`).
- Typed helpers on `Call`: `int`, `float`, `text`, `bool`, `array`, `map`, `function`, `handle`, `handle_id`,
  `check_handle` (handle table liveness/kind check) and generic `arg`/`set` with `FromVal`/`IntoVal` traits
  (`i64`, `f64`, `bool`, `str`, `Val`, `Vec`, `Option`, `Map<str, T>`). Errors name function and argument.
- Handles `Val.Handle { kind, id }`: identity equality, `<Kind #id>` display (`<File #3>`), `type_of` `"handle"`,
  opaque to arithmetic; methods such as `file.read()` dispatch to registered native `read(file)`;
  `HandleTable` tracks live ids so stale or wrong-kind handles are script errors.
- `Host` service (`e.register_host(name, arity, doc)` and `e.run_with_host(script, mut ctx)` with
  `needs { bloodscript.Host }`): mix pure and I/O service natives in one script; `Host` layer errors are
  catchable by script `try/catch` with call-site line/column, limit errors never catchable. Library stays `caps: []`.
- Host calls script: `e.call(script, "name", args, mut ctx)?` and `e.call_val(script, fn_val, args, mut ctx)?`
  (each call on a fresh VM so no memory-accounting accumulation). Persistent `Scope` (`e.create_scope`,
  `scope.set_global`/`get_global`, `e.compile_in_scope`, `e.run_scope`, `e.eval_scope`) keeps globals and earlier
  functions across chunks. Host constants (`e.set_const`), optional function docs and `e.registered()` listing.
- Per-run limits (`e.run_with_limits`), stats (`e.run_with_stats` -> `steps`, `memory_bytes`,
  `peak_memory_bytes`, and `Vm.steps_used`/`memory_used`) and pausable `Runner` (`e.runner`,
  `runner.run_for(budget)` returning `.Paused` or `.Done(v)`).

## Language (milestones 1–4)

- Values: unit `()`, `bool`, `i64`, `f64`, strings with escapes (`\n`, `\r`, `\t`, `\\`, `\"`, `\0`),
  arrays `[1, 2]` and string-keyed maps `#{ key: value, "k 2": value }`.
- `let`, assignment (`=` and `+= -= *= /= %=`), value-copy semantics (`let b = a` copies containers; nested
  stores `a.b[2].c = x` mutate in place without deep-copying containers; compound place assignment
  evaluates index expressions once). Plain `=` to a missing map key (`m.x = 1`, `m["x"] = 1`) inserts it;
  out-of-range indices, missing-key reads and missing intermediate steps are positioned script errors.
- `if/else` expressions (including `else if` and omitted `else`), `while`, `loop` (also an expression
  yielding `break value`), `for x in array`, `for i in a..b` and `a..=b` (safe at `i64::MAX`), `break`/`break value`,
  `continue`, `return`.
- `fn` with recursion and mutual recursion, calls, last expression is the script result.
- Closures `{ x => body }` capturing by value at creation, named functions as values, runtime arity checks
  when calling function values, and higher-order methods `map`, `filter`, `reduce`, `each`, `any`, `all`,
  `find`, `sort`, `sort_by`. `map`, `filter`, `sort` and `sort_by` return a new array and leave the original array unchanged.
- `match` expressions with literals, `|` alternatives, ranges, binding names, `_` and `if` guards.
- `throw value` and `try { ... } catch (e) { ... }`: runtime errors and native `c.err` errors arrive as a
  `{message, line, col}` map, thrown values arrive as themselves, and limit errors are never catchable.
- Comparison (`== != < <= > >=`), short-circuit `&& ||`, `!`; checked integer arithmetic and IEEE float
  arithmetic with mixing rules in `PLAN.md`. `to_int`/`to_float` conversions never trap.
- String interpolation `"$x ${expr}"` with real error positions inside `${...}` and `$$` for a literal `$`.
- Method calls `x.f(y)` on places by reference (built-ins): `len`, `push`, `pop`, `insert`, `remove`,
  `contains`, `keys`, `values`, `to_string`, `type_of` (plus `to_int`, `to_float`). Non-place receivers
  work by value. `x.f(y)` on script functions or natives with matching arity `f(x, y)` sugar calls by value.
- Block expressions `{ let a = 2; a * 3 }` when braces are not closure parameters; closures `{ x => ... }`.
- Block expressions `{ let a = 2; a * 3 }` when braces are not closure parameters; closures `{ x => ... }`.
- Comments `//` and newline-terminated statements with optional `;`.

## Limits (`Limits` on `e.limits`)

| Limit | Default | Meaning |
|---|---|---|
| `max_steps` | 1,000,000 | VM instruction steps plus size-proportional copy/slot steps |
| `max_call_depth` | 128 | VM script frame depth (host stack is never used for script calls) |
| `max_parse_depth` | 256 | Parser recursion and AST node height (hard ceiling 512) |
| `max_string_len` | 1,048,576 | Max bytes of one string (literals, `+`, interpolation, `push`, `to_string`) |
| `max_memory` | 67,108,864 | Budgeted live memory in slots, operand stack, captures, HOF frames and containers |
| `max_value_depth` | 64 | Container nesting depth (hard ceiling 512; enforced for host values too) |
| `max_params` | 255 | Max parameters per function |
| `max_args` | 255 | Max call arguments |
| `max_slots` | 65,535 | Max local/parameter slots per function |
| `max_source_len` | 1,048,576 | Max source bytes (checked before lexing/parsing) |

`max_value_depth` is capped at 512 internally; parser recursion is hard-capped at 512 frames even if
`max_parse_depth` is raised. `PLAN.md` Status lists remaining milestone 5–6 gaps.
