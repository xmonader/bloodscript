# bloodscript

An embeddable, sandboxed scripting language for Blood programs (targeting Blood `0.0.25`, pure Blood,
`caps: []`, no FFI). `PLAN.md` is the specification and roadmap; this repository currently delivers
milestone 1 (the walking skeleton).

## Layout

- `package.blood`, `src/` — library package `bloodscript` (`src: "src"`, `caps: []`).
- `workspace.blood` — workspace grouping `.`, `cli` and `spikes/embedding`, pinned to toolchain `0.0.25`.
- `cli/` — workspace member `bloodscript_cli` (entry `bloodscript_cli.main`) that runs scripts.

## Build and test

With `~/.local/blood` on `PATH`:

```sh
blood check
blood lint
blood test
blood build bloodscript_cli.main -o .work/bloodscript
```

Run the CLI directly (or through `blood run bloodscript_cli.main -- ...`):

```sh
.work/bloodscript -e '1 + 2 * 3'
.work/bloodscript path/to/script.bs
```

The CLI prints the script's last expression (unless it is unit), prints script or usage errors to
stderr with line and column, and exits with `0` on success, `1` on script/IO errors and `2` on bad CLI
arguments.

## Embedding

From another package or namespace, qualify the public `bloodscript` names (there are no imports in Blood):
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

A native is a `fn(mut C, mut Call) -> ()`: arguments arrive in `c.args` (`c.int(i)` / `c.text(i)` read
them and set `c.err` on a type mismatch), the return value goes in `c.ret` and a script-visible error
goes in `c.err`. Native indices are fixed at compile time to their registration order, so keep the
registration set unchanged between `compile` and `run`.

## Milestone 1 language

- Values: `i64` integers, `bool` (`true`, `false`), unit (`()`), strings with escapes
  (`\n`, `\r`, `\t`, `\\`, `\"`, `\0`).
- `let`, assignment (`=`, `+=`, `-=`, `*=`, `/=`, `%=`), value-copy semantics for strings.
- `if/else` as an expression (including `else if` and omitted `else`), `while` loops.
- `fn` declarations with recursion and mutual recursion, calls, `return`, last expression as result.
- Comparison (`==`, `!=`, `<`, `<=`, `>`, `>=`), short-circuit `&&` and `||`, `!`.
- Checked arithmetic (`+ - * / %`, unary `-`, plus string concatenation with `+`): overflow,
  `i64::MIN / -1`, `MIN % -1` and division by zero are script errors, never host traps.
- `//` line comments, newline-terminated statements with optional `;` separators.
- Limits on VM steps, VM call depth and parser nesting; errors carry line and column.
