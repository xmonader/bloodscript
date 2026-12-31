# Sandbox security model

`bloodscript` is a pure-Blood interpreter library (`caps: []`, no FFI, no `Unsafe`). This page states
what the sandbox guarantees, what it does **not** guarantee, and how to choose limits for untrusted
code. `PLAN.md` records the trap-source audit and hardening decisions.

## What the sandbox guarantees

### 1. No ambient host capabilities

- The library package declares `caps: []` and never opens files, sockets, processes or environment
  variables. Scripts have no `import`, `eval` or module loading.
- A script can only reach host functionality you explicitly register on its `Engine`:
  - pure natives `e.register(name, arity, fn(mut C, mut Call), doc?)` (no host I/O capabilities of their
    own in `fn`, only whatever `ctx` holds);
  - service-backed functions `e.register_host(name, arity, doc?)` dispatched to your `bloodscript.Host`
    service layer under `e.run_with_host` (`needs { bloodscript.Host }`). Plain `e.run` refuses service
    functions with a catchable `requires run_with_host` script error instead of performing I/O.
- Unknown functions and wrong arity for named global functions/natives fail at **compile time**.
  Function-value calls (`f(1)`, `m.h(1)`, `a[0](1)`) check function type and arity at run time.

### 2. Script calls never use the host call stack

- Script functions, recursion, mutual recursion, closures and higher-order callbacks all execute on the
  VM's own `frames` stack (`max_call_depth`, default 128). Higher-order methods (`map`, `filter`,
  `reduce`, `each`, `any`, `all`, `find`, `sort`, `sort_by`) are VM frame state machines.
- `sort` and `sort_by` use bottom-up merge sort (`O(n log n)` comparisons and moves). An inconsistent
  comparator cannot loop forever: cursors advance monotonically through fixed merge blocks.
- Lexer/parser nesting and AST node heights are bounded (`max_parse_depth`, default 256, hard ceiling
  512), bounding recursive compiler walks (`free_in_expr`, AST height/collector, height traversal).

### 3. Memory, string, nesting, source and step budgets are checked before allocating

- Every live VM slot and operand-stack entry's byte size is cached incrementally (`slot_bytes`,
  `stack_bytes` on each frame) and reconciled on stack/slot mutations, so `mem_bytes` is an exact live
  byte budget (`val_mem`) and never requires walking a whole container to push/pop/store one element.
  `Vm.recount_mem()` equals `vm.memory_used()` after both successful and failed runs, and returns to
  baseline `0` after `Done` on a fresh VM.
- Pre-allocation checks cover string concatenation, interpolation, display, array/map literals, host
  return values, closure captures, HOF outputs and call-frame slots. `Vm.mem_bytes` accounts for HOF
  scratch/output buffers and unwound frames, including HOF frames unwound by caught callback errors.
- Container values copy on assignment, argument passing and storage (closures capture by value), so
  scripts never alias host `Vec`/`Map` data. Reference cycles cannot form through captures.
- Strings and containers enforce `max_string_len` (default 1 MiB) and `max_value_depth` (default 64,
  hard ceiling 512 even if `max_value_depth` is raised higher). Native `c.err` error messages larger
  than `max_string_len` become non-catchable limit errors rather than unbounded error maps. Uncaught
  `throw` messages are formatted through `val_to_string_limited` with the configured string cap.
- Map keys are strings stored hash-free in `ScriptMap`: a single sorted `Vec` leaf for 0..32 entries
  (`Small`, empty map allocates nothing) and a B+ tree above 32 entries (`Tree`, leaf capacity 32, compacted
  arena with no free-list slots retained after removal, ascending-edge split 28/5). Lookup, insert and remove
  are `O(log n)` with bounded shifts of at most 32 entries per leaf, always iterated in sorted key order. No
  hashing is used on script map keys, so hash-flooding from untrusted keys is impossible by construction.

### Real heap vs accounted bytes and how to size `max_memory`

`val_mem` (and therefore `max_memory`) is a **budgeted byte count**, not an exact RSS measurement: scalars
account `32` bytes, array elements account `val_mem` of the element, strings account `32 + byte_len` and
maps cache a byte count `map_val_mem` (`Small`: `64 + 96*n (+16)` plus per-entry string-heap and value
payload cost; `Tree`: cached node buffers, separator keys and leaf entries, updated incrementally and in
`O(1)` to read). Incremental caches are exact: `vm.recount_mem()` equals `vm.memory_used()` and matches
independent recomputation after stores, clones, method calls and caught errors.

Real heap measured deterministically with `std.perf.heap_bytes()` deltas of `.clone()` (compact copy heap):

| Value kind | Real compact heap / `val_mem` |
|---|---:|
| Empty map (`#{}`) | `0` bytes allocated (`val_mem` 64) |
| Maps of 1, 17, 33, 200, 10,000 entries (asc, desc, permuted) | **0.50x – 0.92x** |
| Emptied maps (after 33–10,000 entries removed) and half-removed maps copied | `0` bytes (empty) / **0.86x** (half) |
| Arrays of ints (incl. after many `pop` or `remove(0)`, then copied) | **2.02x – 2.24x** |
| Strings | `0x` (<= 23 B SSO), **0.57x – 1.03x** (longer) |
| Closures (captures) | **0x** (none) to **1.80x** |

End-to-end peak process RSS measured with `--max-memory 67108864` (64 MiB) and loops retaining values
(process baseline RSS and allocator metadata included), before vs after round-10 map fix:

| Workload | Before RSS (factor of 64 MiB) | After RSS (factor of 64 MiB) |
|---|---:|---:|
| 200-key map emptied then copied in a loop | 1,803 MiB (28.2x) | **93 MiB (1.45x)** |
| Empty map `#{}` pushed in a loop | 539 MiB (8.4x) | **93 MiB (1.45x)** |
| 1-key map `#{x:1}` pushed in a loop | 513 MiB (8.0x) | **174 MiB (2.72x)** |
| 17-key / 33-key map pushed in a loop | 146 / 140 MiB (2.3x / 2.2x) | **66 / 61 MiB (1.03x / 0.95x)** |
| One map growing in ascending key order | 385 MiB (6.0x) | **167 MiB (2.61x)** |
| One map growing in descending key order | 198 MiB (3.1x) | **93 MiB (1.45x)** |
| Arrays of ints / small arrays / short strings pushed in a loop | 165 / 179 / 157 MiB (2.6x / 2.8x / 2.4x) | **165 / 179 / 157 MiB (2.58x / 2.80x / 2.45x)** |

Arrays built by built-ins are allocated at their exact length. A vector grown one push at a time starts
with room for five 72-byte values, which made short built-in results cost far more than charged. Peak RSS
of a release CLI with `--max-memory 67108864`, keeping results until the memory limit stops the script,
before and after that change:

| Results kept | Before | After |
|---|---:|---:|
| `a.chunks(1)` / `a.chunks(3)` of 200,000 items | 307 / 185 MiB (4.8x / 2.9x) | **142 / 140 MiB (2.2x / 2.2x)** |
| `a.enumerate()` / `a.zip(a)` of 200,000 items | 217 / 225 MiB (3.4x / 3.5x) | **144 / 151 MiB (2.3x / 2.4x)** |
| `[1].take(1)` / `[1].filter(..)` | 371 / 371 MiB (5.8x / 5.8x) | **179 / 179 MiB (2.8x / 2.8x)** |
| `#{k: 1}.entries()` / `"a=b".split_once("=")` / `[1].partition(..)` | 319 / 267 / 278 MiB (5.0x / 4.2x / 4.3x) | **160 / 173 / 143 MiB (2.5x / 2.7x / 2.2x)** |
| 11-item `filter(..)` results | 266 MiB (4.2x) | **187 MiB (2.9x)** |

Regex and date results measured the same way: kept `regex_find` maps 59 to 73 MiB (0.9x to 1.2x),
`regex_find_all` 65 MiB (1.0x), `regex_split` 173 MiB (2.7x) and `time_parts` maps 91 MiB (1.4x).

Worst factor observed is **about 2.9x** of the accounted budget in process RSS (11-item arrays, whether
built by a built-in or by a script's own `push` loop; driven by 72-byte `Val` slots vs 32-byte scalar
accounting plus allocator overhead). To cap process RSS near `R` for untrusted scripts, set `max_memory`
to about **`R / 3`** (e.g. `max_memory = 64 MiB` for a ~200 MiB RSS ceiling), plus keep per-script native
overhead in mind.

### 4. Scripts cannot trap the host through arithmetic, indexing or UTF-8

- Integer `+ - * / %` and unary `-` use checked arithmetic (`MIN / -1`, `MIN % -1` and overflow are
  positioned script errors; division/modulo by zero are positioned script errors).
- Mixed `i64`/`f64` comparisons compare exact values without rounding `i64` at 2^53. `to_int` rejects
  `NaN`, `±inf` and out-of-range floats with a positioned script error and never clamps or returns `0`.
- Array indices and map keys are bounds-checked; index expressions in compound stores are evaluated
  once. Non-constant-time built-in and place operations pre-charge size-proportional steps.
- Byte offsets used for slicing in the lexer and display are guarded by bounds and
  `is_char_boundary`; UTF-8 lead width decoding checks lead-byte masks without overlap traps.
- Deep value equality, display, memory and depth walks have explicit depth caps (`512`, `256`). Drop and
  clone run on depth-capped values (at most 512 nested containers).

### 5. Limit errors are never catchable; runtime errors unwind cleanly

- Limit errors (step budget, memory budget, call depth, string length, value nesting, source length)
  carry `limit_error = true` and bypass all `try/catch` handlers. `try { while true {} } catch (e) { 1 }`
  fails with `step limit exceeded` under a bounded step limit.
- Catchable runtime errors and `c.err` / `Host` errors arrive in `catch` as
  `#{ "message": ..., "line": ..., "col": ... }`; `throw value` delivers `value` itself. Unwinding is
  iterative and restores operand stack, frame stack, try-handler stack and `mem_bytes`. `return`,
  `break` and `continue` through `try` frames close handlers correctly (`UnwindTry`, frame pruning).
- `ScriptError.trace` is capped at **32** `TraceFrame { name, line, col }` entries (innermost first),
  even on infinite recursion, and `display()` prints those frames for the CLI.
- Pausing a `Runner` at slice boundaries never bypasses `max_steps`, memory, string or depth limits: the
  slice budget yields between instructions (`VmExit.Yield`), distinct from limit failures.

### 6. Regular expressions cannot run away

The `regex_*` built-ins use the library's own automaton engine. It does not backtrack over the text once per
possibility, so `(a+)+$` costs the same order of work as `a+$`: the work of one search is bounded by the
program size times the text length. Repeated searches can still be quadratic (`find_all` of `a+b|a` on a
long run of `a` scans to the end for every match), which the step budget stops.

- The pattern is at most **4,096 bytes** and the compiled program at most **10,000 instructions**, both
  checked before the work they bound. At most 64 capture groups and 64 levels of nesting.
- Steps are charged for the pattern (before compiling, also when compiling then fails), for the program, for
  decoding the text and for building results. The engine gets the script's **remaining** steps as its work
  budget, **4 work units per step** (a unit is one instruction, position, capture slot copied or class range
  tried), and what it used is charged afterwards. An unlimited `max_steps` stays unlimited.
- Measured on a release build, a step spent on a regex built-in takes 10 to 70 ns of real time, against 40
  to 100 ns for a step of a plain loop, array index or map insert. So a regex cannot buy more time per step
  than ordinary code.
- Compile memory, the decoded text, the search threads and the results are checked against the memory
  left **before** they are allocated; `find_all` and `split` stop at the number of items that would fit.
  These checks are upper bounds, so a script close to its limit may be refused a little early. Result
  strings obey `max_string_len`.
- Exceeding the pattern, program, step, memory or string limit ends the script and cannot be caught. Only a
  malformed pattern or replacement is a catchable error.

The date built-ins check the format and output length against `max_string_len` and the memory left before
building the text.

## What the sandbox does **not** guarantee

1. **Host natives and `Host` layers are trusted code.** Anything reachable through a registered native
   or `Host` method is allowed to a script, subject only to what your function checks. A native that
   writes a file by user-supplied path lets scripts write files. Validate all `Call` arguments with the
   `c.*` helpers and expose minimal capability-shaped functions, never raw shell/SQL/eval-style calls.
2. **A running native or `Host.call` cannot be preempted by VM step limits.** If a native loops forever,
   sleeps or blocks on network I/O, `Engine.run` blocks until it returns. Run untrusted host plugins in
   separate processes with OS timeouts if you cannot trust them to return.
3. **Host memory allocated inside a native before it returns is outside `mem_bytes`.** Limits check host
   return values on entry and count them against `max_memory`, but a buggy native that allocates 10 GiB
   internally before returning can OOM the process on its own. Apply OS/container memory limits (and
   RLIMIT_AS) for hard process-level protection.
4. **Handles are identity tokens, not capabilities.** `Val.Handle { kind, id }` is opaque to scripts, and
   `HandleTable` checks kind and liveness (`live` flag) so stale or wrong-kind handles produce script
   errors. However, a handle `(kind, id)` refers to the object with that id in the host's table: the host
   must enforce per-user/per-request object ownership when resolving `id` to host data. Do not mix
   objects from different trust domains in one shared `HandleTable` without access checks.
5. **Function values are code references, not capabilities.** `FnValue` carries a `code_hash` of its
   function body; `CallValue`, `e.call_val` and HOF callbacks reject function values whose `code_hash`
   does not match the target script's `FnInfo` (preventing cross-script index mix-ups). Function values
   with identical function bodies (recompiled identical code) have equal `code_hash` and are
   interchangeable. Do not pass `Val.Func` values across mutually untrusted tenants expecting access
   isolation — isolation comes from running tenants in separate `Engine`/`Vm` runs.
6. **Native re-registration semantics.** Re-registering a name replaces it in place at the same index
   (last registration wins). Changing arity or kind (`native` vs `host`) changes the registry fingerprint,
   so already-compiled scripts fail `native registry mismatch` on `Engine.run`. Keeping the same arity
   changes the function body used by subsequent native calls (including between `Runner` slices); a native
   cannot mutate the borrowed `Engine` mid-run through the safe `fn(mut C, mut Call)` ABI.
7. **Linear collection costs still cost CPU within budget.** A 1M-step budget permits bounded but
   non-trivial work (map insert/remove/search steps grow only `O(log n)` with small bounded leaf shifts,
   while copying, equality, display, `keys()`/`values()`/`entries()` and array copies are linear and
   charged by size). Choose tighter limits for strict latency targets (see below).
8. **Timing side channels and nondeterminism from hosts.** Script wall-clock time can depend on host
   native results or `Host` service behavior; language semantics themselves are deterministic given
   the same host responses and limit settings (except host-provided values).
9. **CLI defaults are for the script's owner, not untrusted tenants.** The CLI defaults to **no step
   limit** (`u64::MAX`) and 256 MiB memory so a user's own long-running scripts finish. For untrusted
   input pass `--max-steps` and `--max-memory`, or embed with library `Limits.default()`.

## Choosing limits

All limits are fields on `Limits` (`Engine.limits` at compile time, or per-run `Limits` passed to
`run_with_limits`, `run_with_stats`, `Runner` via `runner_with_limits`, `Vm.create`). Library defaults
are designed for untrusted scripts:

| `Limits` field | Library default | Hard ceiling / notes | Guidance for untrusted code |
|---|---|---|---|
| `max_steps` | 1,000,000 | `u64` budget, includes copy/place/builtin size steps | Keep 1M for request handlers (~tens of ms typical); lower to 100k–300k for tight latency. VM instructions count steps; host native time does not. |
| `max_memory` | 64 MiB | Live `val_mem` byte budget (real RSS can reach ~2.9x budget; see sizing above) | Lower to 4–16 MiB for small rule scripts. Budget ~3x `max_memory` for process RSS. |
| `max_call_depth` | 128 | VM frames (incl. HOF and callback frames) | 32–64 for simple scripts. |
| `max_parse_depth` | 256 | Hard cap 512 (also bounds AST node heights) | Keep default 128–256. |
| `max_string_len` | 1 MiB | Bytes per string, including error messages and displays | 16–64 KiB for short configs. |
| `max_value_depth` | 64 | Hard cap 512 | Keep 16–64 for JSON-like data. |
| `max_params` / `max_args` | 255 / 255 | Per function/call | Usually keep default. |
| `max_slots` | 65,535 | Local + param slots per function | Lower (e.g. 512) to cap frame memory and catch huge generated functions early. |
| `max_source_len` | 1 MiB | Checked before lexing/parsing | 16–256 KiB for user snippets; stops giant literal/token streams before parse. |

Practical recipes:

- **Untrusted request snippet (library / embedding):** keep `Limits.default()`, optionally tighten
  `max_steps` (e.g. 250,000), `max_memory` (8–16 MiB), `max_string_len` (64 KiB), `max_value_depth` (32).
  Expose only pure native functions that copy small inputs; expose handles only with host-side ownership
  checks. Avoid registering `Host` service functions that perform privileged I/O.
- **Running a script file as the developer (CLI):** `.work/bs script.bs` uses no default step limit and
  256 MiB memory. Add `--max-steps 5000000 --max-memory 134217728` when running third-party scripts.
- **Pausable execution (`Runner`):** drive with `runner.run_for(e, slice_steps)` where `slice_steps` is
  small (e.g. 1,000–10,000) to interleave other work between slices; genuine `max_steps` and `max_memory`
  limits still apply across slices and remain uncatchable.

## Local verification and fuzzing

`make check` (`./scripts/check.sh`) runs `blood check`, `blood lint`, `blood test`, a `blood test --fuzz`
campaign on the VM-lane tape fuzz tests, `--seeds` sweeps on compiler/VM/pause/display property tests,
the built-CLI hostile smoke corpus and `docs/embedding.md` code-block compilation, with independent jobs
in parallel. `make fuzz` runs larger fuzz and seed sweeps. See `PLAN.md` for the trap audit and measured
campaign counts.

## Milestone 6 additions to the security model

- String `.len()` (and `s[i]` / `s[a..b]` indexing and slicing) counts **characters** (Unicode code points),
  while `max_string_len` continues to budget string **bytes** checked before allocating. Character walks in
  indexing and slicing are linear in string byte size and pre-charged with extra steps proportional to that
  size, so repeated character indexing of a large string cannot bypass the step limit.
- Standard-library built-ins added in milestone 6 (`split`, `join`, `replace`, `repeat`, `pad_left`,
  `pad_right`, `chars`, `lines`, `unique`, `concat`, `flatten`, `zip`, `merge`, `sort_desc`, `json_parse`,
  `json_stringify` and numeric/string helpers) are non-mutating, routed through `CallBuiltinValue`, and
  have size-proportional step charges computed **before** `run_builtin` runs. Output-producing string/JSON
  functions check `max_string_len` and memory headroom (or per-append byte budget) before appending so an
  over-limit allocation is never performed first. `unique` and `group_by` pre-charge their quadratic
  comparison budgets so hostile inputs stop at the step limit. Sort uses bottom-up merge sort (`O(n log n)`
  real and charged work).
- JSON parsing and stringifying cap nesting at `min(max_value_depth, 128)` and guard all byte indexing and
  slicing bounds. `json_parse` errors report 1-based line/column inside the JSON text inside their message
  (`at line L, col C`) and in `e.line`/`e.col`.
- Module imports resolve only through the host's `ModuleLoader` layer. The pure library (`caps: []`) never
  reads files by itself: the CLI supplies a filesystem layer, and embedders control which modules and paths
  are readable by their own layer. Module graph traversal caps depth at 64 and total loaded modules at 256,
  and rejects cycles with a positioned script error. Module `let`/`fn` exports and import bindings follow
  normal value-copy and closure capture-by-value rules.
- Limit errors, host errors with `limit_error`, and host errors carrying `exit_code` (such as the CLI's
  `exit(code)` native) are **never catchable** by script `try/catch`. Script-visible runtime/JSON/I/O errors
  remain catchable with positions so scripts can recover from data or I/O failures safely.
