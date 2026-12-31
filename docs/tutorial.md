# Bloodscript tutorial

Bloodscript is a small scripting language embedded in Blood programs or run from its CLI. This tutorial
walks from running your first script to modules, host I/O and embedding. Every `bs` and `sh` block below
is executed by `scripts/check_docs.py` (as part of `make check`) and checked for exact stdout and exit
code 0.

## 1. Install and run scripts

Install the CLI into `~/.local/bin` (put that directory on `PATH`) with `make install`, or build a local
binary with `blood build bloodscript_cli.main -o .work/bloodscript`.

Run scripts in any of these ways:

- `bloodscript hello.bs a b c` runs a file; inside the script `args()` returns `["a", "b", "c"]`.
- `bloodscript -e '1 + 2'` runs an expression/script string and prints non-unit results.
- `echo 'print(40 + 2)' | bloodscript -` runs a script read from stdin.
- Add `#!/usr/bin/env bloodscript` on the first line, `chmod +x hello.bs`, then run `./hello.bs`.
- Bare `bloodscript` starts the REPL (`:help`, `:vars`, `:quit`), which also works with piped stdin.

Shell mode examples (run verbatim by the docs test against a built `bloodscript`):

```sh
bloodscript -e 'print(6 * 7)'
printf 'print("piped works")\n' | bloodscript -
bloodscript --version
```

```out
42
piped works
bloodscript 0.6.0
```

Comments run from `//` to end of line, or nested `/* ... */` for block comments anywhere whitespace fits.
A newline inside a block comment separates statements just like a plain newline (e.g. `let a = 1 /*\n*/ let b = 2`).

A script's last expression is its return value when embedded; the script CLI does not auto-print a file's
last value, so scripts use `print(...)` for output. `-e` prints non-unit last values.

```bs
print("hello bloodscript")
let who = "world"
let year = 2026
print("hi ${who}, year=${year + 1}")
```

```out
hello bloodscript
hi world, year=2027
```

## 2. Values, arithmetic and strings

`i64` integers use checked arithmetic: overflow, division by zero and `MIN / -1` are script errors, never
host crashes. Floats are IEEE 754 (`0.1 + 0.2` etc.). Strings are UTF-8 and `.len()` counts characters.
Escapes in quoted strings are `\n \r \t \\ \" \0` and `\u{HEX}` (like `\u{1F600}` -> 😀). String
interpolation is `$name` or `${expr}` inside `"..."`, and `$$` writes a literal `$`. Raw backtick strings
have no escapes and no interpolation; both string forms can span multiple lines.

```bs
print(7 / 2)
print(7 % 2)
print(0x10 + 0b101)
print(try { 1 / 0 } catch (e) { "caught at " + e.line.to_string() + ":" + e.col.to_string() })
let text = "Héllo 😀"
print(text.len())
print(text[4])
print(`raw $not_interpolated \n`)
```

```out
3
1
21
caught at 4:15
7
o
raw $not_interpolated \n
```

## 3. Arrays, maps, places and copy semantics

Arrays are `[1, 2]`; maps have string keys `#{ name: "ana", age: 30 }` (or quoted keys `"k 2"`). Maps keep
sorted keys. Assignment, arguments and storage copy containers: `let b = a` makes an independent copy.
Nested assignment `m.items[0] = ...` and mutating built-in methods on place receivers (`push`, `pop`,
`insert`, `remove`) modify in place without copying intermediate containers. Index expressions in a
compound or nested assignment are evaluated exactly once. Compound operators include arithmetic
`+= -= *= /= %=` and bitwise/shift `&= |= ^= <<= >>=` (shift amounts must be `0..63`), and evaluate to `()`. Reading a missing map key (`m.nope`) is an
error, while `=` to a missing key inserts it. **Careful:** mutating methods `push`, `pop`, `insert` and
`remove` return a value (or `()` for `push`/`insert`) and mutate the place — write `a.push(x)`, never
`a = a.push(x)` (the second overwrites `a` with unit `()`). Plain `len`, `keys()`, `values()` and `m.get(k, d)`
return new values without mutating.

```bs
let a = [1, 2]
let b = a
b.push(3)
print("a=${a} b=${b}")
let m = #{ items: [10, 20] }
m.items.push(30)
m["extra"] = "inserted by assignment"
print(m.items)
print(m.get("missing", 99))
print("age" in #{ age: 1 })
```

```out
a=[1, 2] b=[1, 2, 3]
[10, 20, 30]
99
true
```

## 4. Functions, `const`, closures and method chains

Top-level `fn` functions are visible inside other functions and support recursion. Top-level `const` is
folded at compile time and visible inside all functions; a top-level `let` variable is also shared **live**
with top-level `fn`s: `fn bump() { count += 1 }` updates the top-level `let count` itself on every call (and
can be written before or after `let count`). Reading a top-level `let` before its `let` has run is a catchable
error (`variable 'count' is used before it is set`); parameters and locals shadow it, and a `let` inside a
block/loop/function is local rather than top-level. Closures and nested `fn`s differ: they capture variables
**by value when created** (even a top-level `let` or a variable inside a top-level `fn`), so `let snap = { => count }`
keeps the value `count` had when `snap` was made, while a closure body reassigning a captured variable only
changes its own captured copy. Closure bodies can be multi-line (`let n = 1; { => n }` inside another closure works).

Methods on script functions or natives (`fn f(x, y)`) pass the receiver first by value (`x.f(1)` calls
`f(x, 1)`), while built-in mutating methods on places pass a reference. Method calls on arrays/maps/strings
use built-in methods first. You can give your own functions built-in names like `fn sum(xs)`: free calls
`sum(xs)` call YOUR function in its scope, while method calls `xs.sum()` still call the built-in. Method
chains can continue on the next line starting with `.`.

```bs
const SCALE = 3
fn area(x) { x * SCALE }
let offsets = [1, 2, 3]
let add = { base => { v => v + base } }
let plus10 = add(10)
print(area(5))
print(offsets.map({ x => plus10(x) }))
print([1, 2, 3]
    .map({ x => x * 4 })
    .filter({ x => x >= 8 }))
```

```out
15
[11, 12, 13]
[8, 12]
```

## 5. Loops, labels and ranges

`for` iterates arrays, strings, maps and integer ranges (`..` exclusive, `..=` inclusive). Use `for k, v in m`
for key/value pairs, `for i, x in arr` for index/value and `for c in s` for characters. `loop` is an expression
and labelled loops (`outer: for ...`) let `break outer value` or `continue outer` exit from deep nesting.
Labels work on `for`, `while` and `loop`, and `loop`/`while` (also with labels like `outer: loop { ... }`) can
be used as expressions returning `break value`.

```bs
let sum = 0
for k, v in #{ a: 3, b: 4 } {
    sum += v
}
for i, x in [10, 20] { sum += i * x }
fn for_in_str_count() {
    let cs = []
    for c in "é😀" { cs.push(c) }
    cs.len()
}
let found = 0
search: for i in 0..20 {
    for j in 0..20 {
        if i + j == 7 { found = i * 10 + j; break search }
    }
}
print(sum)
print(found)
print(for_in_str_count())
```

```out
27
7
2
```

## 6. `match`, higher-order methods and errors

`match` supports literals, `|` alternatives, ranges, binding names, `_` wildcards and `if` guards.
Higher-order methods run callbacks in VM frames (never host recursion). `map`, `filter`, `sort` and
`sort_by` return a **new** array and leave the original array unchanged.

`try { ... } catch (e) { ... }` catches runtime and host errors as `#{ message, line, col }` maps and
thrown values directly (so `throw #{ code: 9 }` catches with `err` equal to that map). Limit errors (steps,
memory, call depth, string/value size) are never catchable. `throw`, `return`, `break` and `continue` can
also appear in expression positions such as `_ => throw "bad"`.

For map lookups with a default you can use `m.get("key", default)` or unit coalescing `??`: `a ?? b` returns
`a` unless `a` is unit `()`, in which case it evaluates and returns `b` (skipping `b` otherwise). Combined
with expression `return`, `let x = m.get("k") ?? return 0` returns early from the enclosing function.

```bs
let data = [5, 1, 4, 2]
let sorted = data.sort()
let classified = data.map({ x =>
    match x {
        1 | 2 => "small"
        n if n > 4 => "big"
        _ => "mid"
    }
})
print(sorted)
print(data)
print(classified)
let t = try { throw #{ reason: "custom", code: 9 } } catch (err) { err.code * 2 }
print(t)
```

```out
[1, 2, 4, 5]
[5, 1, 4, 2]
["big", "small", "mid", "small"]
18
```

Notice `sorted` is `[1, 2, 4, 5]` while `data` stays `[5, 1, 4, 2]` because `sort` returns a new array.

## 7. JSON and formatting

`json_parse` turns JSON objects into maps, arrays into arrays and `null` into unit `()`. `json_stringify`
produces compact deterministic JSON with sorted keys. `format` formats templates with `{}` placeholders or
numbers with fixed decimal digits.

```bs
let obj = json_parse("{\"name\":\"ana\",\"scores\":[10, 20],\"active\":true}")
let scores = obj["scores"]
print(scores.sum())
print(json_stringify(#{ total: scores.sum(), name: obj["name"] }))
print(format("{} scored {}", obj["name"], scores.sum()))
```

```out
30
{"name":"ana","total":30}
ana scored 30
```

## 8. Modules, files and processes on the CLI

On the CLI, `import "path" as name` reads another file relative to the importing script's directory and
binds its exported top-level `let`/`const`/`fn` names in a map `name`. Modules run once per script run, in
dependency order. A missing module or an error inside a module reports the file name, line and column.

File layout example (module `tools/mathx.bs` next to `main.bs`). `.bs` is optional in the import path
(`import "./tools/mathx" as m` also finds `mathx.bs`); if a module cannot be found, the error lists every
path tried. This example creates the two files under `.work/` and runs them, so the docs test verifies it:

```sh
mkdir -p .work/doccheck/tutmod/tools
cat > .work/doccheck/tutmod/tools/mathx.bs <<'MOD'
fn triple(x) { x * 3 }
const PI_APPROX = 3.1416
MOD
cat > .work/doccheck/tutmod/main.bs <<'MAIN'
import "./tools/mathx" as m
print(m.triple(7) + m.PI_APPROX)
MAIN
bloodscript .work/doccheck/tutmod/main.bs
```

```out
24.1416
```

The CLI also provides host functions through `bloodscript.Host` (full signatures and error messages in
[stdlib.md](stdlib.md#cli-host-natives-only-in-the-bloodscript-cli-or-a-host-that-registers-them)):
`print(...)` (space-separated args), `eprint(x)`, `input()` or `input("prompt: ")`, `args()`, `env(name)`,
`exit(code)` (never caught), `read_file`, `write_file`, `append_file`, `list_dir`, `exists`, `make_dir`,
`remove_file`, `run(cmd)` (shell command string) or `run(program, ["arg1", "arg2"])` (**no shell**, runs
program directly with argument array), `now()`, `sleep(ms)`, `random(n)`, `rand_float()`, `is_dir`, `is_file`,
`rename`, `cwd` and the pure `path_join`, `path_dir`, `path_base`, `path_ext`, `path_normalize`. Both return
`#{stdout, stderr, code, ok}` for `run`; file and process I/O failures are **catchable** script errors.

```bs
let r = run("printf 'alpha\nbeta\n'")
print(r.ok)
print(r.stdout.lines().join("|"))
let a = args()
print(a)
```

```out
true
alpha|beta
[]
```

To run files and processes inside your own host without the CLI, register your own `Host` layer and call
`e.run_with_host` (library `run` never touches host effects), or implement `ModuleLoader` for your storage.
Continue with the [language reference](language.md), [stdlib reference](stdlib.md) and
[embedding guide](embedding.md).
