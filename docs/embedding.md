# Embedding bloodscript

`bloodscript` is a pure-Blood library (`caps: []`, no FFI, no `Unsafe`). Host I/O enters either through
plain native functions (`fn(mut C, mut Call)`) that mutate the host context you pass in, or through the
`bloodscript.Host` service wired with `provide` and run with `e.run_with_host`. Script calls never recurse
on the host stack; limit errors (steps, memory, call depth, string/value size, source size) are never
catchable by scripts. Ordinary script runtime errors, `c.err` native errors and `Host` service errors are
catchable by script `try/catch`.

## 1. Manifest and installing from Git

As a Git dependency in your package's `package.blood` (Blood 0.0.25 toolchain pinned in your
`workspace.blood`):

```text
Package {
    name: "my_app",
    deps: [
        Dep { name: "bloodscript", source: .Git { url: "https://github.com/xmonader/bloodscript.git", branch: "main" }, caps: [] }
    ],
    caps: []
}
```

From the command line:

```text
blood pkg add github:xmonader/bloodscript --branch main   # or --tag v0.1.0 / --rev <40-hex sha>
blood pkg lock
```

`blood pkg add github:xmonader/bloodscript --branch main` writes the exact `Dep` shown above (`.Git` url
ending in `.git`, `branch: "main"`) and adds `bloodscript` as a dependency. Blood's package manager
requires a revision selector (`@tag`, `--tag`, `--branch` or `--rev`): bare
`blood pkg add github:xmonader/bloodscript` without a selector is refused with
`Git dependency 'bloodscript' requires a revision selector`. Then run `blood pkg lock`, `blood check`,
and refer to public symbols with their full namespace (`bloodscript.Engine`, `bloodscript.Val`,
`bloodscript.Call`, `bloodscript.ScriptError`, `bloodscript.Host`); Blood has no `import` statements.
The repository root's `package.blood` is `Package { name: "bloodscript", src: "src", caps: [], test_caps: [.Stdio] }`:
the library `src/` stays `caps: []` (`test_caps` only permits tests to wire `std.sys.Stdio.Null` into a test
`Host` layer), while `cli/`, `examples/embed/` and `spikes/embedding/` are separate workspace members and
are not dependencies of the root package.

## 2. Pure natives, argument helpers and context

A native is `fn(mut C, mut Call) -> ()` (a stored function pointer cannot capture, so host state travels
in `C`). Read arguments with helpers on `Call`: `int`, `float`, `text`, `bool`, `array` (`Vec<Val>`),
`map` (`Vec<MapField>` sorted snapshot via `entries()`), `script_map` (`ScriptMap` copy), `function` (`FnValue`)
and `handle`. Every helper returns `Option` and on a type
mismatch sets `c.err` to a message naming the function and argument index, for example
`sum2: argument 1 must be an integer`. A `c.err` error becomes a script error positioned at the call site.

```blood
namespace doc_ex_1

struct Calc {
    calls: u64,
}

fn add2(mut c: Calc, mut call: bloodscript.Call) {
    let a = call.int(0)
    let b = call.int(1)
    if a is .Some(x) && b is .Some(y) {
        c.calls += 1
        call.ret = .Int(x + y)
    }
}

fn all_types(mut c: Calc, mut call: bloodscript.Call) {
    let flag = call.bool(0)
    let items = call.array(1)
    let opts = call.map(2)
    let fnv = call.function(3)
    if flag is .Some(f) && items is .Some(xs) && opts is .Some(fs) && fnv is .Some(_) {
        let _ = (f, xs, fs)
        call.ret = .Bool(true)
    }
}

fn last_error(e: bloodscript.Engine<Calc>, src: str, mut h: Calc) -> bloodscript.ScriptError {
    let s = e.compile(src) catch { x => return x }
    let v = e.run(s, mut h) catch { x => return x }
    bloodscript.ScriptError { msg: "expected error, got ${bloodscript.val_display(v)}", line: 0, col: 0 }
}

test "pure natives and argument helpers" {
    let e = bloodscript.Engine.create<Calc>()
    e.register("add2", 2, add2, "add two ints")
    e.register("all_types", 4, all_types, "check typed args")
    let s = e.compile("add2(20, 22)")?
    let h = Calc { calls: 0 }
    assert bloodscript.val_eq(e.run(s, mut h)?, .Int(42))
    assert h.calls == 1

    let e2 = last_error(e, "add2(1, \"bad\")", mut h)
    assert e2.msg == "add2: argument 1 must be an integer" && e2.line == 1 && e2.col == 1
}
```


### Map values and the `ScriptMap` API (round 9 change)

What changed for embedders: `bloodscript.Val.Obj` now carries `bloodscript.ScriptMap` instead of
`Vec<MapField>`. Maps are stored **hash-free** (layout refined in round 10): maps of 0..32 entries use `ScriptMap.Small`
(a single sorted `Vec<MapField>`; an empty map allocates **zero** heap and `Small` stores no arena), and
maps above 32 entries use `ScriptMap.Tree` (a **hash-free B+ tree**, leaf capacity 32, flat node arena
compacted on removal so no free-list nodes are retained or copied, ascending-edge split bias 28/5 so
sequential keys keep non-root leaves >= 87% full, and an incrementally maintained cached byte size).
`ScriptMap` itself is a `pub enum` with private-field `SmallMap`/`MapTree` payloads; construct and inspect
it through the API below, never by matching fields. Lookup, `m[k] = v`, `m[k] += 1`, insert and remove
take `O(log n)` comparisons and bounded leaf moves (`<= 32` entries per shift), never `O(n)` shifts, and
still use **no hashing** (hash flooding from untrusted keys remains
impossible). Iteration order is still strictly sorted by key, and copying, equality, display and
`keys()`/`values()`/`entries()` materialization remain linear in entry count (and are charged linearly).
`MapField { key, val }` is unchanged and `Engine.set_const` still uses sorted `Vec<MapField>` internally.

Public `ScriptMap` API (`bloodscript` package):

- Create: `bloodscript.ScriptMap.new()` (empty map), `bloodscript.map_of([...])` or
  `bloodscript.ScriptMap.of([...])` from a `[MapField]` list (duplicate keys overwrite).
- Read: `m.len() -> u64` (O(1)), `m.is_empty() -> bool`, `m.get(key) -> Option<Val>` (clones value),
  `m.contains(key) -> bool`.
- Update: `m.set(key, val)` inserts or overwrites (drops old value), `m.insert(key, val) -> Option<Val>`
  inserts or replaces and returns the previous value when replaced, `m.remove(key) -> Option<Val>`
  removes and returns the removed value without cloning (`.None` if missing).
- Iterate in sorted key order: `m.keys() -> Vec<str>`, `m.values() -> Vec<Val>`,
  `m.entries() -> Vec<MapField>` (each returns a fresh snapshot, so mutating it does not change `m`), or
  simply `for k in m.keys() { ... }` / `for f in m.entries() { ... }`.
- Memory accounting: `bloodscript.map_val_mem(m) -> u64` is the exact `val_mem` byte budget contribution
  of the map (`O(1)` cached read, or `<= 32`-entry sum for `Small`), covering leaf/node buffer overhead
  rather than just logical element bytes. `.clone()` is structural and compact (no free nodes).
- From natives: `call.map(i)` still returns `Option<Vec<MapField>>` (`m.entries()` snapshot); use
  `call.script_map(i)` to get `Option<ScriptMap>` (a map copy) when building or updating maps without
  re-parsing. Construct script maps for `call.ret` with `Val.Obj(m)`. `Map<str, T>` `FromVal`/`IntoVal`
  conversions work unchanged.

```blood
namespace doc_ex_map_api

test "ScriptMap create get set remove iterate and Val.Obj" {
    let m = bloodscript.ScriptMap.new()
    m.set("b", .Int(2))
    m.set("a", .Int(1))
    let prev = m.insert("a", .Int(10))
    assert prev is .Some(.Int(1)) && m.len() == 2
    assert m.get("a") is .Some(.Int(10)) && m.contains("b") && !m.contains("z")
    let removed = m.remove("b")
    assert removed is .Some(.Int(2)) && m.len() == 1
    m.set("c", .Int(3))
    let ks = m.keys()
    assert ks.len() == 2 && ks[0] == "a" && ks[1] == "c"

    let v = bloodscript.Val.Obj(m.clone())
    assert bloodscript.val_display(v) == "#{\"a\": 10, \"c\": 3}"
    let back = m.entries()
    assert back.len() == 2 && back[0].key == "a" && bloodscript.val_eq(back[1].val, .Int(3))

    // Passing a map to a native and reading it via script_map or entries.
    let m2 = bloodscript.map_of([bloodscript.MapField { key: "x", val: .Int(7) }])
    assert m2.get("x") is .Some(.Int(7)) && m2.entries()[0].key == "x"
}
```

## 3. FromVal and IntoVal conversions

`bloodscript.FromVal` (`fn from_val(v: Val) -> Option<Self>`) and `bloodscript.IntoVal`
(`fn into_val(v: Self) -> Val`) convert between script values and Blood values for `i64`, `f64`, `bool`,
`str`, `bloodscript.Val`, `Vec<T>` (`T: FromVal`/`IntoVal`), `Option<T>` (`()` maps to `.None` and back) and
string-keyed `Map<str, T>` (`std.Map<str, T>`). Free helpers `bloodscript.from_val<T>(v)` and
`bloodscript.to_val(v)` wrap the traits. Generic `c.arg<T>(i, "expected type description")` and
`c.set(value)` plug these straight into `Call`.

```blood
namespace doc_ex_2

struct SumHost { total: i64 }

fn sum_map(mut h: SumHost, mut c: bloodscript.Call) {
    let .Some(m) = c.arg<Map<str, i64>>(0, "a string-to-int map") else { return }
    let total: i64 = 0
    for (k, v) in m.entries() {
        let _ = k
        total += v
    }
    c.set(total)
}

test "trait conversions and generic helpers" {
    let e = bloodscript.Engine.create<SumHost>()
    e.register("sum_map", 1, sum_map, "sum values in map")
    let s = e.compile("sum_map(#{ b: 2, a: 3 })")?
    let h = SumHost { total: 0 }
    assert bloodscript.val_eq(e.run(s, mut h)?, .Int(5))

    let nums = bloodscript.from_val<Vec<i64>>(bloodscript.Val.Arr([.Int(4), .Int(5)]))
    if nums is .Some(ns) {
        assert ns.len() == 2 && ns[1] == 5
        assert bloodscript.val_eq(bloodscript.to_val(ns), bloodscript.Val.Arr([.Int(4), .Int(5)]))
    } else {
        assert false
    }

    let opt: Option<i64> = .None
    assert bloodscript.val_eq(bloodscript.to_val(opt), bloodscript.Val.Unit)
}
```

## 4. Handles and handle tables

Handles are `Val.Handle { kind, id }` (`bloodscript.val_handle(kind, id)` constructs one). They are opaque
to scripts: arithmetic and indexing on them are positioned script errors, equality compares `(kind, id)`
identity only, `type_of` returns `"handle"`, and display formats `<KIND #id>` (for example `<File #3>` or
`<Customer #1>`). Copying a `Val.Handle` copies the identity (two handles to the same object still compare
equal); handles are not deep-copied host objects.

`bloodscript.HandleTable` lives in host state (or service state) and owns handle lifetimes in O(1):
`alloc(kind)` returns a `Val.Handle`, `alloc_id(kind)` the id, `free(kind, id)` retires it, and
`c.check_handle(table, arg_index, kind)` checks variant, kind and liveness together, returning `Option<u64>`
and setting `c.err` (catchable positioned script error) on wrong kind or stale id. `c.handle(i)` and
`c.handle_id(i, kind)` are the unchecked-by-table variants.

Methods on handles dispatch to registered natives by normal method-name sugar: `file.read()` calls the
registered native `read(file)` (`argc + 1` total arguments must match at compile time). The native then
extracts and validates the handle from `c.args[0]`. A handle field/method without a matching registered
native is a positioned script error.

```blood
namespace doc_ex_3

struct Files {
    table: bloodscript.HandleTable,
    contents: Vec<str>,
}

fn open_doc(mut f: Files, mut c: bloodscript.Call) {
    let .Some(text) = c.text(0) else { return }
    f.contents.push(text)
    c.ret = f.table.alloc("File")
}

fn read_doc(mut f: Files, mut c: bloodscript.Call) {
    let .Some(id) = c.check_handle(f.table, 0, "File") else { return }
    if id >= 1 && id <= f.contents.len() { c.ret = .Text(f.contents[id - 1].clone()) }
}

fn close_doc(mut f: Files, mut c: bloodscript.Call) {
    let .Some(id) = c.handle_id(0, "File") else { return }
    if f.table.free("File", id) { c.ret = .Bool(true) } else { c.err = .Some("already closed") }
}

test "handle methods display and stale id error" {
    let e = bloodscript.Engine.create<Files>()
    e.register("open_doc", 1, open_doc, "open file handle")
    e.register("read", 1, read_doc, "read handle")
    e.register("close_doc", 1, close_doc, "close handle")
    let s = e.compile("let f = open_doc(\"hi\")\nlet out = f.read()\nclose_doc(f)\nlet msg = try { f.read() } catch (err) { err.message }\n[out, msg]")?
    let h = Files { table: bloodscript.HandleTable.create(), contents: [] }
    let v = e.run(s, mut h)?
    assert v is .Arr(xs) && xs.len() == 2
    if v is .Arr(xs) {
        assert bloodscript.val_eq(xs[0], .Text("hi"))
        assert xs[1] is .Text(m) && m.contains("stale or unknown handle #1")
    }
    assert bloodscript.val_eq(e.run(e.compile("to_string(open_doc(\"x\"))")?, mut h)?, .Text("<File #2>"))
}
```

## 5. Host service and run_with_host

For host functions that need I/O or runtime services, declare a layer of `bloodscript.Host`:

```text
pub service Host {
    fn call(name: str, args: [Val]) -> Val fails { ScriptError };
}
```

Register service-backed script functions with `e.register_host(name, arity, doc?)`. Under
`e.run_with_host(script, mut ctx)?` (which has `needs { bloodscript.Host }`), calls to those functions invoke
`Host.call(name, args)` on your provided layer, while pure `e.register` natives in the same script still
call their `fn(mut C, mut Call)` with your `ctx`. Errors raised by `Host.call` or set in `c.err` are
catchable by script `try/catch` with the script's call-site line and column; sandbox limit errors bypass
`catch`. Calling a service-registered function through plain `e.run` is a catchable script error saying it
requires `run_with_host`. Layers can declare `needs { ... }` (such as `std.sys.Stdio`) and use that service
inside their methods while the `Host` interface itself stays minimal.

```blood
namespace doc_ex_4

struct App { base: i64 }

fn base_of(mut a: App, mut c: bloodscript.Call) {
    c.ret = .Int(a.base)
}

layer Host.Rules: bloodscript.Host {
    fn call(name: str, args: [bloodscript.Val]) -> bloodscript.Val fails { bloodscript.ScriptError } {
        if name == "square" {
            if args.len() == 1 && args[0] is .Int(n) { return bloodscript.Val.Int(n * n) }
            fail bloodscript.ScriptError { msg: "square needs int", line: 0, col: 0 }
        }
        if name == "explode" {
            fail bloodscript.ScriptError { msg: "backend unavailable", line: 0, col: 0 }
        }
        fail bloodscript.ScriptError { msg: "unknown op $name", line: 0, col: 0 }
    }
}

test "mixed pure and Host service natives with catchable errors" {
    let e = bloodscript.Engine.create<App>()
    e.register("base_of", 0, base_of, "host base")
    e.register_host("square", 1, "square via service")
    e.register_host("explode", 0, "fails via service")
    let s = e.compile("let b = base_of()\nlet sq = square(b)\nlet msg = try { explode() } catch (e) { e.message }\n[sq, msg]")?
    let h = App { base: 4 }
    provide { Host.Rules } {
        let v = e.run_with_host(s, mut h)?
        if v is .Arr(xs) {
            assert bloodscript.val_eq(xs[0], .Int(16))
            assert bloodscript.val_eq(xs[1], .Text("backend unavailable"))
        } else { assert false }
    }
}
```

## 6. Calling script functions from the host

`e.call(script, "name", args, mut ctx)?` calls a script function by name and
`e.call_val(script, fn_val, args, mut ctx)?` calls a function value `Val` (`Val.Func`, such as a closure
returned from `e.run`) keeping its captures. Both run each call on a fresh VM frame stack, so repeated
calls do not accumulate memory accounting, and return a `Val` (or fail with a positioned
`bloodscript.ScriptError` on unknown function, wrong arity, wrong type or uncaught script failure). A
compiled `Script` can be reused across many calls, `run`s and contexts. Because `e.call` and `e.call_val`
start a fresh VM whose top-level `let` slots have not run their `let` statements, a called function that
reads a top-level `let` fails with the catchable positioned error `variable 'x' is used before it is set`
(never traps). To call a function against live, persistent top-level variables use a `Scope`:
`e.call_in_scope(mut scope, script, "name", args, mut ctx)?` and
`e.call_val_in_scope(mut scope, script, fn_val, args, mut ctx)?` share the `Scope`'s variables with chunks
run via `e.run_scope`/`e.eval_scope` and write updates back to the `Scope` on normal completion. Like
`run_scope`, an uncaught error in `call_in_scope` leaves `Scope` globals at their pre-call values (script
`try/catch` inside the called function catches errors internally and keeps completed assignments).

```blood
namespace doc_ex_5

struct H { n: u64 }

fn bump_host(mut h: H, mut c: bloodscript.Call) {
    h.n += 1
    if c.int(0) is .Some(x) { c.ret = .Int(x + 1) }
}

test "host calls script and function values" {
    let e = bloodscript.Engine.create<H>()
    e.register("inc", 1, bump_host, "increment")
    let s = e.compile("fn f(x) { inc(x) }")?
    let h = H { n: 0 }
    assert bloodscript.val_eq(e.call(s, "f", [.Int(41)], mut h)?, .Int(42))
    assert h.n == 1

    let sc = e.compile("let maker = { k => { n => n + k } }\nmaker(10)")?
    let fnv = e.run(sc, mut h)?
    assert bloodscript.val_eq(e.call_val(sc, fnv, [.Int(5)], mut h)?, .Int(15))
}
```

## 7. Persistent scope

`let scope = e.create_scope()` creates a `bloodscript.Scope` shared across runs. `scope.set_global(name, val)`
and `scope.get_global(name) -> Option<Val>` read and write globals from the host. `e.eval_scope(mut scope, src, mut ctx)?`
compiles and runs a script chunk against the scope; `e.compile_in_scope(mut scope, src)?` returns a reusable
`Script` chunk and `e.run_scope(mut scope, script, mut ctx)?` runs it. Top-level `let` names become persistent
global slots, and top-level `fn` functions remain callable by name in later chunks (redefining a function
name makes later calls use the newer function). Host-set globals are visible to scripts without declaring them
first. Top-level `fn` functions share `Scope` top-level `let` variables **live** across chunks and host
calls (`call_in_scope`), while closures and nested `fn`s capture values by value at creation. Error behavior
matches earlier `Scope` runs: assignments made before an error caught inside the script persist into `Scope`;
if a chunk fails with an **uncaught** error, `Scope` keeps its pre-chunk values (that chunk's uncommitted
global writes are discarded).

```blood
namespace doc_ex_6

test "persistent scope across chunks and host globals" {
    let e = bloodscript.Engine.create<u64>()
    let scope = e.create_scope()
    scope.set_global("count", .Int(10))
    let h: u64 = 0
    let _ = e.eval_scope(mut scope, "let base = 5\nfn twice(n) { n * 2 }", mut h)?
    assert bloodscript.val_eq(e.eval_scope(mut scope, "count = count + 1\ntwice(count) + base", mut h)?, .Int(27))
    let _ = e.eval_scope(mut scope, "let inc = { x => x + base }", mut h)?
    assert bloodscript.val_eq(e.eval_scope(mut scope, "inc(4)", mut h)?, .Int(9))
    if scope.get_global("count") is .Some(cv) {
        assert bloodscript.val_eq(cv, .Int(11))
    } else { assert false }

    // Top-level fns and chunks share live top variables in Scope; call_in_scope updates Scope.
    let sb = e.compile_in_scope(mut scope, "let shared = 100\nfn add_s(n) { shared += n\nshared }")?
    let _ = e.run_scope(mut scope, sb, mut h)?
    assert bloodscript.val_eq(e.call_in_scope(mut scope, sb, "add_s", [.Int(5)], mut h)?, .Int(105))
    assert bloodscript.val_eq(e.eval_scope(mut scope, "shared", mut h)?, .Int(105))
    // Uncaught chunk error discards uncommitted writes, matching Scope run semantics.
    let _bad = try e.eval_scope(mut scope, "shared = 777\n1 / 0", mut h)
    assert _bad is .Err
    assert bloodscript.val_eq(scope.get_global("shared") ?? .Unit, .Int(105))
}
```

## 8. Host constants, docs, registry listing, per-run limits and stats

- `e.set_const(name, value)` sets a host constant embedded in subsequently compiled scripts (changing it
  later affects new compilations, not already-compiled `Script`s). Locals and parameters shadow constants.
- `e.register(name, arity, native, doc)` and `e.register_host(name, arity, doc)` take an optional doc string
  (default `""`). Re-registering an existing name replaces arity, function/layer target, doc and kind in
  place at its original slot (last registration wins).
- `e.registered()` returns `Vec<RegisteredItem>` (`name`, `arity`, `doc`, `kind` where `kind` is `"native"`,
  `"host"` or `"const"`), listing pure natives, service functions and host constants in deterministic order.
- `e.run_with_limits(script, mut ctx, limits)` enforces `limits` for one run only and leaves `e.limits`
  untouched. `e.run_with_stats(script, mut ctx, limits)` returns `(Val, RunStats)` with `steps`,
  `memory_bytes` and `peak_memory_bytes`. On a `Vm` or `Runner`, `steps_used()` and `memory_used()` read
  live counters (`peak_mem_bytes` field on `Vm` is the high-water mark).

```blood
namespace doc_ex_7

fn run_lim_error(e: bloodscript.Engine<u64>, s: bloodscript.Script, lim: bloodscript.Limits, mut h: u64) -> bloodscript.ScriptError {
    let v = e.run_with_limits(s, mut h, lim) catch { x => return x }
    bloodscript.ScriptError { msg: "expected error, got ${bloodscript.val_display(v)}", line: 0, col: 0 }
}

test "constants listing per-run limits and stats" {
    let e = bloodscript.Engine.create<u64>()
    e.set_const("BASE", .Int(100))
    let s = e.compile("BASE + 1")?
    let h: u64 = 0
    assert bloodscript.val_eq(e.run(s, mut h)?, .Int(101))
    e.set_const("BASE", .Int(500))
    assert bloodscript.val_eq(e.run(s, mut h)?, .Int(101))
    assert bloodscript.val_eq(e.run(e.compile("BASE")?, mut h)?, .Int(500))

    let items = e.registered()
    assert items.len() == 1 && items[0].name == "BASE" && items[0].kind == "const"

    let loop_s = e.compile("while true {}")?
    let lim = bloodscript.Limits.default()
    lim.max_steps = 200
    assert run_lim_error(e, loop_s, lim, mut h).msg == "step limit exceeded"
    assert e.limits.max_steps == 1_000_000

    let (v, st) = e.run_with_stats(e.compile("let a = [1, 2, 3]\na.reduce(0, { acc, x => acc + x }) + BASE")?, mut h, bloodscript.Limits.default())?
    assert bloodscript.val_eq(v, .Int(506))
    assert st.steps > 0 && st.peak_memory_bytes > 0 && st.peak_memory_bytes >= st.memory_bytes
}
```

## 9. Pausable runs

`e.runner(script, ctx)` (or `e.runner_with_limits(script, ctx, limits)`) creates a `bloodscript.Runner<C>`
holding the VM, compiled script and host context `ctx`. `runner.run_for(e, budget_steps)?` runs until at
most `budget_steps` more instructions execute (pure native calls inside the slice run inline and their
results resume the VM) and returns `bloodscript.RunProgress.Paused` or `.Done(value)`. Later calls to
`run_for` resume from the exact VM state. Hitting `limits.max_steps` (a genuine limit, not slice exhaustion)
still fails with an uncatchable `step limit exceeded` error. Service-registered `Host` functions are for
`run_with_host`; under `run_for` they fail as positioned catchable script errors pointing to `run_with_host`.

```blood
namespace doc_ex_8

test "run for N steps and resume later" {
    let e = bloodscript.Engine.create<u64>()
    let s = e.compile("let total = 0\nfor i in 0..500 { total += i }\ntotal")?
    let runner = e.runner(s, 0)
    let pauses: u64 = 0
    loop {
        match runner.run_for(e, 100)? {
            .Paused => { pauses += 1 },
            .Done(v) => {
                assert bloodscript.val_eq(v, .Int(124_750))
                break
            },
        }
        if pauses > 10_000 { assert false; break }
    }
    assert pauses > 3
    assert runner.vm.steps_used() > 500
    assert runner.vm.memory_used() <= runner.vm.peak_mem_bytes
}
```

## 10. Modules, scope variables and richer error fields

- Script modules (`import "path" as name`) resolve through `bloodscript.ModuleLoader`:
  `e.compile_modules(src, importer_name)` and `e.run_modules(src, importer_name, ctx)` both carry
  `needs { bloodscript.ModuleLoader }`. `ModuleLoader.load(path, importer)` returns
  `ModuleFile { path, source }` and may fail with a `ScriptError` (`line == 0` means position at the
  `import` path string in `importer`). `ModuleFile.path` is the canonical identity used to deduplicate
  modules: each module body executes once per script run in topological order. The CLI supplies its own
  `ModuleLoader` layer that resolves relative to the importing file and canonicalizes with `Fs.resolve`.
- Module syntax and runtime errors report the module's path in `ScriptError.file`, positions relative to
  that module's source, and `ScriptError.source_text` containing that module's source text. `TraceFrame`
  also has `file` and stack trace lines use `name (file:line:col)` when `file` is non-empty. Top-level
  functions of the main script always carry the script's file on every frame (header and trace), module
  wrapper frames are labeled `<module path>`, and `Scope` chunks attach per-chunk sources so errors inside
  earlier-chunk `fn`s show the defining chunk's source line. Internal `__bs_` names never appear in error
  messages, trace names, `:vars` or `to_string`/`type_of` output.
- `ScriptError` also exposes `hint` (did-you-mean string, `""` when none) and `exit_code` (`Option<i64>`):
  a `Host` layer can fail with `exit_code: .Some(n)` to request a non-catchable process/script exit, which
  `Engine.run_with_host` and `Engine.run_scope_with_host` propagate without letting script `try/catch`
  swallow it. Host errors flagged `limit_error` are likewise non-catchable.
- `bloodscript.format_error_with_source(err, src)` formats the `file:line:col: msg` (or `line L, col C: msg`)
  header, source line with a `^` caret, trace and hint. It prefers `err.source_text` when present, so passing
  `""` for `src` renders the exact module source for module errors.
- Persistent scopes have `Scope.variable_names(scope) -> Vec<str>`, and `e.run_scope_with_host(mut scope,
  script, mut ctx)` (`needs { bloodscript.Host }`) runs a scope-compiled chunk with host natives while
  keeping globals and functions across chunks. Failed `compile_in_scope` calls roll back provisional
  `let` globals so a failed chunk never leaves half-added variable names in the scope.

```blood
namespace doc_ex_9

struct HitCtx { hits: u64 }

fn count_hit(mut c: HitCtx, mut call: bloodscript.Call) {
    let _ = call
    c.hits += 1
    call.ret = .Unit
}

layer DocMemLoader: bloodscript.ModuleLoader {
    fn load(path: str, importer: str) -> bloodscript.ModuleFile fails { bloodscript.ScriptError } {
        let _ = importer
        if path == "shared" {
            return bloodscript.ModuleFile { path: "shared", source: "count_hit()\nlet value = 40\nfn twice(x) { x * 2 }\n" }
        }
        if path == "left" {
            return bloodscript.ModuleFile { path: "left", source: "import \"shared\" as s\nfn val() { s.value + 1 }\n" }
        }
        if path == "right" {
            return bloodscript.ModuleFile { path: "right", source: "import \"shared\" as s\nfn val() { s.value + 2 }\n" }
        }
        fail bloodscript.ScriptError { msg: "not found", line: 0, col: 0 }
    }
}

test "modules through a custom in-memory ModuleLoader run once and report module errors" {
    let e = bloodscript.Engine.create<HitCtx>()
    e.register("count_hit", 0, count_hit)
    let script = provide { DocMemLoader } {
        e.compile_modules("import \"left\" as l\nimport \"right\" as r\nimport \"shared\" as s\nl.val() + r.val() + s.twice(1)", "app/root.bs")?
    }
    let c = HitCtx { hits: 0 }
    let v = e.run(script, mut c)?
    // shared.value = 40 -> left = 41, right = 42, s.twice(1) = 2 -> sum 85; shared ran once.
    assert bloodscript.val_eq(v, .Int(85)) && c.hits == 1

    let bad = provide { DocMemLoader } { try e.compile_modules("import \"missing\" as m\n1", "app/root.bs") }
    match bad {
        .Ok(_) => assert false,
        .Err(err) => {
            assert err.file == "app/root.bs" && err.line == 1 && err.col == 8
            assert bloodscript.format_error_with_source(err, "").contains("module 'missing' not found")
        },
    }
}
```

## 11. Natives with a range of argument counts

`e.register_range(name, min_arity, max_arity, run, doc)` and `e.register_host_range(name, min_arity, max_arity, doc)`
register a native whose accepted call argument count is `min_arity..=max_arity` inclusive. `arity` in
`RegisteredItem` is the minimum and `max_arity` is the effective maximum. Calling a range native with fewer
than `min_arity` or more than `max_arity` arguments is a compile-time error
(`"wrong arity for 'NAME': expected MIN..MAX, got N"`); inside the native or `Host` op `c.args` / `args` holds
exactly the passed arguments (`c.args.len()`). Re-registering a range native with fixed `register`/`register_host`
resets it to fixed arity. Range arities are part of the native registry fingerprint.

```blood
namespace doc_ex_10

fn sum_range_impl(mut _ctx: u64, mut call: bloodscript.Call) {
    let total: i64 = 0
    for i in 0..call.args.len() {
        if call.int(i) is .Some(n) { total += n }
    }
    call.ret = .Int(total)
}

test "register_range allows variable argument counts" {
    let e = bloodscript.Engine.create<u64>()
    e.register_range("sum_range", 0, 3, sum_range_impl)
    let s = e.compile("sum_range() + sum_range(5) + sum_range(1, 2, 3)")?
    let h: u64 = 0
    assert bloodscript.val_eq(e.run(s, mut h)?, .Int(11))
    let bad = try e.compile("sum_range(1, 2, 3, 4)")
    match bad {
        .Ok(_) => assert false,
        .Err(err) => assert err.msg == "wrong arity for 'sum_range': expected 0..3, got 4",
    }
}
```
