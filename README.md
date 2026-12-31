# bloodscript

A small, embeddable scripting language for **Blood 0.0.25**, written in pure Blood (`caps: []`, no FFI).
Scripts compile to bytecode and run on a resumable stack VM with its own frame stack: script calls never
grow the host stack, and CPU, memory, call depth, string size and source size limits are enforced before
work is done. License: **Apache-2.0** (see `LICENSE`).

Website and live playground: https://xmonader.github.io/bloodscript/

- Rich language: `i64`, `f64`, bool, unit, UTF-8 strings, arrays, maps, closures, higher-order methods,
  `match`, `throw`/`try/catch`, `const`, labels, bit operations, string slicing and string interpolation.
- Standard library: string, array, map, number, JSON, regular expression and UTC date built-ins, all step- and memory-charged.
- Regular expressions with bounded matching and UTC date formatting, parsing and calendar parts.
- Modules (`import "path" as name`) with a pluggable `ModuleLoader` service and run-once module execution.
- Batteries-included CLI: file/stdin/`-e` runs, shebang scripts, flags, teaching errors and a persistent REPL.
- Optional host I/O via the abstract `Host` service: embedders choose `run` (pure, no effects) or
  `run_with_host` (`needs { bloodscript.Host }`); scripts can catch host errors at the exact call site.

## Install and run

With Blood 0.0.25 (`~/.local/blood/blood`) on `PATH`, from this checkout:

Install: `make install` builds a release CLI into `~/.local/bin/bloodscript` (add that directory to `PATH`).
Run modes are `bloodscript script.bs arg1 arg2`, `bloodscript -e EXPR`, piped `bloodscript -`, or bare
`bloodscript` for the interactive REPL (`:help`, `:vars`, `:quit`). These shell commands are run by the docs test:

```sh
bloodscript -e 'let a = [1, 2, 3].map({ x => x * 2 }); print(a)'
bloodscript -e 'let a = [1, 2, 3]
print(a)'
echo 'print("hi from stdin")' | bloodscript -
bloodscript --version
```

```out
[2, 4, 6]
[1, 2, 3]
hi from stdin
bloodscript 0.6.0
```

Or without installing, from the repository root: `blood build bloodscript_cli.main -o .work/bloodscript`
then run `.work/bloodscript`. Useful flags: `--max-steps N`, `--max-memory N` (CLI defaults to unlimited
steps and 256 MiB memory for your own scripts; library default is 1,000,000 steps and 64 MiB for untrusted
scripts), `--version`, `--help`. Executable scripts can start with `#!/usr/bin/env bloodscript`.

A taste of the language (`bs` blocks below are run by `scripts/check_docs.py` with exact expected output):

```bs
let items = ["apple", "pear", "plum"]
let labels = items.map({ s => s.upper() }).filter({ s => s.len() > 3 })
print(labels)
print("len=${"é😀".len()} slice=${"héllo"[1..3]}")
print(0x10 + 0b100 + (6 & 3))
```

```out
["APPLE", "PEAR", "PLUM"]
len=2 slice=él
22
```

## Embed in your Blood program

Library manifest (`package.blood`) is already at the repo root with `caps: []`. Add from Git:

`blood pkg add github:xmonader/bloodscript --branch main` (writes `Dep { name: "bloodscript", source: .Git { url: "https://github.com/xmonader/bloodscript.git", branch: "main" } }`), or path dependency `Dep { name: "bloodscript", source: .Path { path: "..." }, caps: [] }`.

```blood
namespace readme_embed_example

struct Calc { calls: u64 }

fn twice(mut c: Calc, mut call: bloodscript.Call) {
    if call.int(0) is .Some(n) {
        c.calls += 1
        call.ret = .Int(n * 2)
    }
}

test "embedding example in README" {
    let e = bloodscript.Engine.create<Calc>()
    e.register("twice", 1, twice, "double a number")
    let script = e.compile("fn f(x) { twice(x) + 1 }\nf(20)")?
    let c = Calc { calls: 0 }
    let v = e.run(script, mut c)?
    assert v is .Int(41) && c.calls == 1
}
```

## Layout, checks and documentation

- `package.blood`, `src/`: library `bloodscript` (`src: "src"`, `caps: []`, pure). `cli/`: `bloodscript_cli`
  package with host natives and filesystem module loader. `bench/`: `blood bench` vs `pkg/lua`.
  `examples/embed/`: order-rules host embedding example. `examples/scripts/`: **35** runnable scripts
  with expected outputs computed independently in Python (`scripts/derive_examples.py`).
- Checks: `make check` runs `blood check`, `blood lint`, `blood test`, fuzz/seed sweeps, hostile-input
  smoke tests, CLI integration tests, all 35 golden examples, and every `blood`, `bs` and `sh` block in docs
  in parallel waves. `make fuzz` runs larger fuzz/seed sweeps.
- Docs: [Tutorial](docs/tutorial.md) · [Language reference & grammar](docs/language.md) ·
  [Standard library](docs/stdlib.md) · [Embedding guide](docs/embedding.md) ·
  [Security & limits](docs/security.md) · [Spec, decisions, benchmarks & status](PLAN.md).

Note: `map`, `filter`, `sort` and `sort_by` return a **new** array and leave the original array alone.
String `.len()` counts characters (code points), while `max_string_len` budgets string bytes.
