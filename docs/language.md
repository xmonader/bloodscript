# Bloodscript language reference

Complete reference for the Bloodscript language (toolchain Blood `0.0.25`). Built-ins are documented in
`docs/stdlib.md`; design decisions, benchmark data and sandbox notes are in `PLAN.md` and `docs/security.md`.

## Source text, statements and comments

Source is UTF-8 text. Statements are separated by newlines or `;` (`;` is lexed like a newline). A newline
is optional before `}` and after `{` or `[` or `,` in lists/blocks. A file may start with a Unix shebang
at byte 0 (`#!/usr/bin/env bloodscript`), skipped like a comment. Line comments start with `//` and end at
the newline. Block comments `/* ... */` nest (`/* outer /* inner */ outer */`), are allowed wherever
whitespace is (including inside `${ ... }` holes and between operators), and `/*` / `*/` inside strings or
`//` line comments is plain text. A newline inside a block comment separates statements just like a plain
newline: `let a = 1 /*\n*/ let b = 2` is two statements, while a newline after `=` or a binary operator is
skipped as usual. Block comments never recurse on the host stack even when nested deeply. An unterminated
block comment is a script error (`unterminated block comment`) at the opening outer `/*`. A `}` inside a
block comment inside `${ ... }` does not close the interpolation. The REPL keeps reading lines until every
open block comment is closed.

## Values and types

| Type | Literal / constructor | Notes |
|---|---|---|
| unit | `()` | `type_of` gives `"unit"`; top-level display is `"()"`; JSON `null` maps to it. |
| bool | `true`, `false` | `type_of` `"bool"`. |
| i64 | `42`, `-17`, `1_000_000`, `0xff`, `0b1010` | 64-bit signed integer. Decimal, hex (`0x`/`0X`) and binary (`0b`/`0B`). Underscores only between digits (no leading/trailing/double `_`). |
| f64 | `1.5`, `0.0`, `1e-3`, `1_000.25` | 64-bit IEEE float. A `.` or exponent makes a literal a float. |
| string | `"hello\nworld"`, `` `raw\n$literal` `` | UTF-8 strings. `"..."` supports escapes and interpolation and allows literal multi-line newlines. Backtick strings are raw: no escapes, no interpolation, multi-line allowed. |
| array | `[1, 2, 3]` | Ordered sequence; elements can have different types. |
| map | `#{ name: 1, "k 2": 2 }` | String-keyed map kept sorted by key, hash-free (a single sorted `Vec` up to 32 entries, B+ tree above; `O(log n)` lookup/insert/remove with bounded leaf shifts). Duplicate literal keys are compile errors. |
| function | `fn` declarations and closures `{ x => x * 2 }` | First-class values, stored in variables/arrays/maps and called through values. |
| handle | Created by host functions | Opaque host object (`Val.Handle { kind, id }`), compared by identity, displayed `<Kind #id>`. |

Escapes in `"..."` are `\n`, `\r`, `\t`, `\\`, `\"`, `\0` and Unicode scalar escapes `\u{HEX}` (1 to 6 hex digits, e.g. `\u{1F600}` -> `"😀"`, `\u{41}` -> `"A"`; surrogates and values above U+10FFFF are errors). Other escapes are positioned lex errors at the backslash.
String interpolation is `$name` or `${expr}`; `$$` emits a literal `$`. Nested string interpolation is
limited to depth 32. Strings support `+` concatenation (`string + string` only) and `< <= > >=` comparisons
in UTF-8 byte/codepoint order. Negative integer literals and `-9223372036854775808` use unary minus.

## Operators and precedence

From lowest to highest precedence (binary operators left-associative; `??` right-associative):

Unit coalescing `a ?? b` (lowest precedence, below `||`): evaluates `a` once; if its value is unit `()` evaluates and returns `b`, otherwise returns `a` and skips `b` entirely. Works with `return`/`throw` expressions such as `m.get("k") ?? return 0` or `?? throw "missing"`. Also `throw`, `return`, `break` and `continue` can be used in expression position wherever a value is expected (e.g. `_ => throw "bad"`); they never produce a value at runtime because they transfer control.

| Precedence | Operators | Rules |
|---|---|---|
| 1 | `||` | Short-circuit boolean OR; operands must be `bool` (else positioned error). |
| 2 | `&&` | Short-circuit boolean AND; operands must be `bool`. |
| 3 | `|` | Bitwise OR on integers (also separates `match` pattern alternatives). |
| 4 | `^` | Bitwise XOR on integers. |
| 5 | `&` | Bitwise AND on integers. |
| 6 | `==`, `!=`, `in` | Equality/inequality; `a in b` desugars to `contains(b, a)`. |
| 7 | `<`, `<=`, `>`, `>=` | Numeric orderings (exact mixed int/float) or string comparisons. |
| 8 | `<<`, `>>` | Left shift (wraps 64-bit bits) / arithmetic right shift (sign-extending floor). Shift amount must be integer `0..63` else script error `"shift amount must be in 0..63"`. |
| 9 | `+`, `-` | Numeric add/sub or string `+` concatenation. |
| 10 | `*`, `/`, `%` | Multiply, divide, remainder (int division truncates toward zero). |

Unary prefix operators: `-` (numeric negation, checked on `i64`), `!` (boolean not), `~` (bitwise integer
not). Bitwise operators require integer operands. `i64` `+`, `-`, `*`, unary `-`, `/` and `%` are checked:
integer overflow, division by zero and `i64::MIN / -1` are script errors with positions, never host traps.
Mixed `Int`/`Float` arithmetic produces `Float`; mixed `Int`/`Float` `==`, `!=` and `< <= > >=` compare
exactly without rounding at `2^53`.

Assignment `=` and compound `+= -= *= /= %= &= |= ^= <<= >>=` are expressions evaluating to unit `()`. Compound errors point at the compound operator token. Targets are
variables or field/index places (`m.x`, `a[2].items[0]`); index expressions in a place path are evaluated
**once**. Plain `=` to a missing final map key (`m.x = 1`, `m["x"] = 1`) inserts it. Reading a missing key,
missing intermediate keys, or `m.x += 1` on a missing key are script errors.

## Variables and `const`

- `let name = expr` declares a mutable lexical local. Inner scopes may shadow outer names. In a persistent
  `Scope`, top-level `let` variables persist across chunks.
- Top-level `const name = expr` folds a **constant expression** at compile time into `Script.consts`:
  literals, arrays/maps of constant expressions, earlier constants (and host constants), and constant
  unary/binary arithmetic, bitwise, comparison or boolean operators. Non-constant initializers fail with
  `"constant initializer must be a constant expression"`; overflow/division by zero in a constant is a
  compile error at the operator. Top-level constants are visible inside **all** functions and closures.
- Block/function-local `const` evaluates at run time into a read-only local slot (shadows outer names and
  can be captured by closures by value).
- Assigning to a script constant (plain or compound) is a compile error `"cannot assign to constant 'name'"`.
  Duplicate top-level `const` names, or names colliding with a native, global `fn` or built-in name, are
  compile errors. Identifiers starting with `__bs_` are reserved for module internals.

## Functions, closures and calls

- Top-level `fn name(a, b) { ... }` defines a global named function (compile-time arity check on direct
  calls). Global functions are visible inside all functions and support recursion and mutual recursion.
- **Live top-level variables:** a top-level `fn` (and script/module top-level code) reads and writes the
  **current** value of a top-level `let` — including nested places (`state.items.push(1)`, `m[k] += 1`).
  The `fn` may be written before or after the `let`. Parameters, local `let` and block `let` shadow it.
  A `let` inside a block, `for`/`while`/`loop` or function body is **not** top-level and is not shared with
  top-level `fn`s (only direct root statements of a script/module/chunk are top-level). Using a top variable
  before its `let` statement has run raises a positioned, **catchable** script error
  `"variable 'x' is used before it is set"` (`limit_error` false) at the read instruction; plain assignment
  `x = value` sets the slot, while reading or compound assignment (`x += ...`) before `let` errors. Assigning
  an undeclared name (`no_such_var = 1`) stays a compile error. Top-level variables are never moved out by
  move-on-last-use (`LoadTop` always copies the value).
- **Closures and nested `fn`s still capture by value** when created, even inside a top-level `fn` or when
  referencing a top-level `let` variable: a closure `{ => x }` snapshots `x`'s current value at closure
  creation, while a top-level `fn` sees `x`'s live value on every call. Nested named `fn` declarations
  capture by value at their `fn` statement creation (and calls through their local name invoke that closure
  value). Move-on-last-use is disabled in any function unit containing child closures/nested functions so
  captures never read moved-out slots.

Live top variable vs closure value snapshot example (run by docs tests):

```bs
let count = 0
fn bump() { count += 1 }
let snap = { => count }
bump()
bump()
print("live count = ${count}")
print("closure snapshot = ${snap()}")
```

```out
live count = 2
closure snapshot = 0
```

**Reentrancy and error semantics for live top variables** (never traps; defined result):
- Place index expressions are evaluated once, left to right, before the store resolves the root.
  For `a[f()] = v` indices then `v` run first, and `StorePlace` applies the write to the **current** `a`
  in top storage (pushes/shrinks `f` made to other elements survive). For compound `a[i] += f()` indices and
  the current leaf value are read first, then RHS runs, and the result leaf is stored into the current root
  container (`count += f()` stores the new value of `count` itself). Method calls `a.push(f())` evaluate
  indices/arguments before mutating the current receiver leaf. If `f()` shrinks `a` or changes its type so
  the place no longer applies, the store raises its normal positioned catchable script error and `a` keeps
  whatever complete changes `f` made.
- `for x in a { ... }` and higher-order methods (`map`, `filter`, `sort_by`, etc.) run over a snapshot taken
  at loop/HOF start; callbacks mutating `a` do not disturb iteration and their writes to `a` persist.
- `try`/`catch` **does not roll back** assignments to top-level variables: assignments completed inside `f`
  before a throw or error remain visible after `catch`, while an outer store skipped by an exception does
  not partially write its target.
- Nested `fn` declarations inside function/block bodies and closure literals `{ x => body }`, `{ a, b => ... }`,
  `{ => ... }` capture free variables **by value at closure creation**. Bodies can be single expressions
  or multi-statement blocks. Named functions themselves are first-class values (`let f = square`).
- A variable may be named after a built-in (`let len = 2`). Closures and nested `fn`s declared where it is
  in scope capture it like any other variable, and a call by that name calls the variable. Elsewhere the
  name means the built-in.
- Calling any function value (`f(1)`, `m.handler(1)`, `a[0](1)`) checks arity at run time and reports a
  script error on mismatch. Function equality compares function identity plus captured values.
- User `fn` names may match built-in or higher-order names: the user function (or host native, or local function variable) shadows the built-in on **free calls** in its scope. Method calls `x.f(...)` keep using the built-in/HOF method for receivers that have one.

### Method dispatch `target.f(args)`

1. Higher-order methods (`map`, `filter`, `reduce`, `each`, `any`, `all`, `find`, `sort`, `sort_by`,
   `map_values`, `group_by`) run as VM higher-order frames (`find` also handles string receivers).
2. Built-ins run as built-ins (`docs/stdlib.md`); mutating built-ins modify place receivers in place.
   Method lookup always prefers HOF/built-ins for receivers that have them, regardless of user `fn` names.
3. Otherwise if a script global `fn` or native named `f` exists, `target.f(a, b)` is sugar for calling
   `f(target, a, b)` **by value** (the receiver is not mutated in place).
4. Otherwise `target.f(a, b)` reads field `f` of `target` and calls that function value with `(a, b)`
   (map of functions / module namespace field call). Missing fields raise positioned script errors.

Method chains may continue on the next line with a leading `.`:

```bs
let total = [1, 2, 3, 4]
    .map({ x => x * 3 })
    .filter({ x => x > 3 })
    .reduce(0, { acc, x => acc + x })
print(total)
print("abcdef".slice(1, 4))
print(["a", "b"].join("-"))
```

```out
27
bcd
a-b
```

```bs
fn fib(n) { if n < 2 { n } else { fib(n - 1) + fib(n - 2) } }
const BASE = 10
fn with_const(x) { x + BASE }
let twice = { x => x * 2 }
let add_both = { a, b => let s = a + b; s }
let zero_arg = { => fib(6) }
print(fib(10) + with_const(1))
print(twice(4) + zero_arg())
let fns = [twice, { x => x + 100 }]
print(fns[0](3) + fns[1](2))
let m = #{ apply: { v => v * 3 } }
print(m.apply(7))
print(add_both(2, 3))
```

```out
66
16
108
21
5
```

## Control flow

- `if cond { ... } else { ... }` is an expression (`else` optional; omitted else yields `()`). Conditions
  must be boolean; non-boolean condition errors point at the condition expression.
- `while cond { ... }` and `loop { ... }` loop; both evaluate to the value given to `break value` (or `()`
  if broken without value). `loop` as an expression supports `let x = loop { break 42 }`.
- `for` loops:
  - Integer ranges: `for i in a..b` (exclusive end) and `for i in a..=b` (inclusive end, safe at `i64::MAX`).
    Bounds must be integers. Range loops take exactly one loop variable.
  - Arrays: `for x in arr` or `for i, x in arr` (`i` is 0-based integer index).
  - Strings: `for c in s` (1-character strings) or `for i, c in s` (`i` is 0-based character index).
  - Maps: `for k, v in m` (key, value) or `for k in m` (keys only); both iterate in sorted key order.
  Loop variables are scoped to the loop body and do not clobber outer variables of the same name.
- `break` / `break value` and `continue` unwind open `try` handlers and operand stack correctly.
- Labels: `name: for ...`, `name: while ...` or `name: loop ...` on `for`, `while` and `loop` attach to the next
  loop (legacy quoted `'name:` form is also accepted). `break name [value]` and `continue name` target that
  loop across any nesting (innermost matching label wins). A plain identifier after `break` is a label
  target when it names an enclosing loop label; otherwise `break expr` breaks with a value. Unknown label
  names on `continue name` and `break name` (when label-like) are errors with positions.
- `return expr` returns from the innermost function. `return` with no expression before newline, `}` or EOF
  returns `()`. Top-level `return` is allowed in root scripts (not in imported modules).

```bs
let result = 'outer: loop {
    for i in 0..10 {
        for j in 0..10 {
            if i * 10 + j == 23 { break 'outer i * 100 + j }
        }
    }
    break 0
}
print(result)
```

```out
203
```

## `match` expressions

`match scrutinee { patterns [if guard] => body, ... }` evaluates `scrutinee` once and chooses the first
matching arm. Arms are separated by newline or `,`; alternatives by `|`.

- Patterns: integer, float, string, bool and unit `()` literals; integer ranges `a..b` / `a..=b` (negative
  bounds allowed); a binding name `x`; wildcard `_`.
- All `|` alternatives in one arm must bind the same variable name, or none.
- Optional `if expr` guard runs with bindings in scope (must evaluate to bool).
- Arm body is an expression or `{ ... }` block; its value becomes the `match` value. If no arm matches, a
  positioned script error is raised.

```bs
fn sign_name(x) {
    match x {
        0 => "zero"
        -10..=-1 | 1..=10 => "small"
        n if n > 100 => "huge"
        _ => "mid"
    }
}
print(sign_name(0) + " " + sign_name(-3) + " " + sign_name(250) + " " + sign_name(50))
```

```out
zero small huge mid
```

## Errors, `throw`, `try/catch` and diagnostics

- `throw value` throws any value. `try { ... } catch (e) { ... }` is an expression.
  - Runtime errors, built-in errors, host errors and pure-native `c.err` errors are catchable: `e` is a map
    `#{ message, line, col }` with error message and line/column (host errors use the host call site position).
  - Thrown values arrive as `e` itself.
  - **Limit errors are NEVER catchable** (steps, memory, call depth, string/value/source size limits), nor
    host errors marked `limit_error` or carrying `exit_code` (such as CLI `exit`).
  - After catch, operand stack, locals, frames, try handlers and memory accounting are restored exactly.
- Uncaught `ScriptError` fields: `msg`, `line`, `col`, `limit_error`, bounded `trace` (up to 32 frames of
  `TraceFrame { name, line, col, file }`, innermost first), `file`, `source_text`, `hint`, `exit_code`.
- `e.display()` formats header + trace + hint; `bloodscript.format_error_with_source(err, src)` renders the
  header, offending source line with `^` caret, trace and hint (`err.source_text` is preferred when set).
- When an error has a known file, every trace frame (`f` as well as `<main>`) carries that `file` and the
  header and trace lines print `file:line:col`. Module wrapper frames are labeled `<module path>` (never
  internal `__bs_` names); internal `__bs_` names never appear in error messages, traces, `:vars` or
  `type_of`/`to_string` output. In `Scope` and the REPL each chunk's functions record that chunk's source
  in `script.sources`, so an error inside a function from an earlier chunk fills `source_text` and renders
  the defining chunk's source line and caret rather than the caller chunk's line.
- Misspelled variables and unknown functions get compile-time `did you mean '...'?` hints; missing map
  fields and unknown methods on non-map receivers get runtime `hint` suggestions.

## Modules

`import "path" as name` is top-level only (nested `import` is a parse error with position). If `path` has no
`.bs` extension and loading `path` fails, the compiler also tries `path + ".bs"`; a load failure error
message lists all paths tried.

- Library entry points `e.compile_modules(src, importer_name)` and `e.run_modules(src, importer_name, ctx)`
  (`needs { bloodscript.ModuleLoader }`) resolve all imports through the supplied `ModuleLoader` service
  (`load(path, importer) -> ModuleFile { path, source }`).
- `ModuleFile.path` is the canonical module identity: each canonical module runs **once per script run**
  in topological order before importing code runs. Top-level `let`, `const` and `fn` names are exported as a
  map bound to `alias`; access via `alias.member` and `alias.fn(x)`. A module's top-level `fn`s share that
  module's own live top-level `let` variables (separate from the importer's and from other modules), one
  instance per script run however many files import it, and fresh per `Engine.run` (or `e.run_modules`).
  The exported map stays a **snapshot**: exported non-function values and the map structure do not change
  when module variables later change, while exported `fn` values called later operate on live module vars.
- Missing-module errors are concise: `module 'path' not found, tried path and path.bs` (or `module 'path.bs' not found` for explicit `.bs` paths) positioned at the import path string. Cycle errors print the full chain of clean display paths (`a.bs -> b.bs -> a.bs`). Cycles, missing modules and errors inside modules carry the clean relative (or user-typed) file path, line and column (`ScriptError.file`,
  `source_text`) and print `file:line:col` headers and per-file stack traces. Cycles include the import chain
  in the message. Duplicate aliases, reserved `__bs_` names and top-level `return` in imported modules are
  compile errors with positions.

## Value and copy semantics

Containers use **value copy semantics** everywhere: assignment, parameter passing, storage in another
container and returns copy values, so mutating one copy never changes another. The deliberate in-place
exceptions are built-in mutating methods on place receivers (`push`, `pop`, `insert`, `remove`, including
nested places like `m.items.push(1)`) and nested place assignment (`a.b[2].c = x`), which update the root
container in place without deep-copying intermediate containers. Higher-order `map`, `filter`, `sort`,
`sort_by`, `map_values`, `filter` and `sort_desc` return new collections and leave the input unchanged.

## Limits

| `Limits` field | Library default | Meaning |
|---|---|---|
| `max_steps` | `1,000,000` | Instruction steps plus size/work-charged steps (checked pre-work) |
| `max_call_depth` | `128` | Maximum simultaneous script call frames (host stack never used for script calls) |
| `max_parse_depth` | `256` | Parser recursion depth and AST height limit (hard ceiling `512`) |
| `max_string_len` | `1,048,576` | Maximum string byte length (checked before allocating) |
| `max_memory` | `67,108,864` | Live budgeted VM memory bytes (slots, stack, captures, containers, HOF frames) |
| `max_value_depth` | `64` | Maximum container nesting depth (hard ceiling `512`) |
| `max_params` | `255` | Maximum function parameters |
| `max_args` | `255` | Maximum call arguments |
| `max_slots` | `65,535` | Maximum local/parameter slots per function |
| `max_source_len` | `1,048,576` | Maximum source byte length (checked before lexing) |

CLI defaults run your own scripts with no step limit (`u64::MAX`), 256 MiB `max_memory` and 64 MiB
`max_string_len`; pass `--max-steps N` and `--max-memory N` to restrict them. Untrusted hosts embedding
the library should keep or tighten library defaults.

## Grammar (informal EBNF)

`NL` is newline or `;` (a newline inside a block comment also produces `NL`). Block comments `/* ... */` are whitespace-like lexical trivia anywhere outside string literals and `//` comments, and emit one `NL` if their text contains a newline. `IDENT`, `LABEL` (`'name` including quote), `INT`, `FLOAT`, `STR`, `RAWSTR`,
`INTERP_STR` are lexer tokens. `{}` means repetition zero or more times, `[]` option, `|` alternatives.

```text
program          ::= { NL } { statement { NL } } EOF
statement        ::= 'import' STR 'as' IDENT
                   | 'let' IDENT '=' expr
                   | 'const' IDENT '=' expr
                   | 'fn' IDENT '(' [ param_list ] ')' block
                   | for_stmt | while_stmt | label_stmt
                   | 'break' [ ( IDENT | LABEL ) ] [ expr ]
                   | 'continue' [ ( IDENT | LABEL ) ]
                   | 'throw' expr
                   | 'return' [ expr ]
                   | expr
statement_sep    ::= (statement | NL) { NL }
block            ::= '{' { statement_sep } [ expr ] '}'
for_stmt         ::= 'for' IDENT [ ',' IDENT ] 'in' expr ( '..' | '..=' ) expr block
                   | 'for' IDENT [ ',' IDENT ] 'in' expr block
while_stmt       ::= 'while' expr block
label_stmt       ::= ( IDENT | LABEL ) ':' ( for_stmt | while_stmt | loop_block )

expr             ::= assign_expr
assign_expr      ::= coalesce_expr [ ( '=' | '+=' | '-=' | '*=' | '/=' | '%=' | '&=' | '|=' | '^=' | '<<=' | '>>=' ) assign_expr ]
coalesce_expr    ::= or_expr [ '??' coalesce_expr ]
or_expr          ::= and_expr { '||' and_expr }
and_expr         ::= bitor_expr { '&&' bitor_expr }
bitor_expr       ::= bitxor_expr { '|' bitxor_expr }
bitxor_expr      ::= bitand_expr { '^' bitand_expr }
bitand_expr      ::= eq_expr { '&' eq_expr }
eq_expr          ::= cmp_expr { ( '==' | '!=' | 'in' ) cmp_expr }
cmp_expr         ::= shift_expr { ( '<' | '<=' | '>' | '>=' ) shift_expr }
shift_expr       ::= add_expr { ( '<<' | '>>' ) add_expr }
add_expr         ::= mul_expr { ( '+' | '-' ) mul_expr }
mul_expr         ::= unary_expr { ( '*' | '/' | '%' ) unary_expr }
unary_expr       ::= ( '-' | '!' | '~' ) unary_expr | postfix_expr
postfix_expr     ::= primary { '(' [ expr_list ] ')' | '[' expr ']' | '[' [ expr ] '..' [ expr ] ']' | '.' IDENT [ '(' [ expr_list ] ')' ] }
expr_list        ::= expr { ',' expr } [ ',' ]

primary          ::= INT | FLOAT | 'true' | 'false' | STR | RAWSTR | INTERP_STR
                   | IDENT | '(' [ expr ] ')' | '[' [ expr_list ] ']' | map_lit
                   | block | if_expr | 'loop' block | match_expr | try_expr
                   | while_stmt | LABEL ':' ( loop_expr | while_stmt ) | closure_lit
loop_expr        ::= 'loop' block
if_expr          ::= 'if' expr block [ 'else' ( block | if_expr ) ]
map_lit          ::= '#{' [ map_entry { ',' map_entry } [ ',' ] ] '}'
map_entry        ::= ( IDENT | STR ) ':' expr
match_expr       ::= 'match' expr '{' { arm ( NL | ',' )+ } '}'
arm              ::= pattern { '|' pattern } [ 'if' expr ] '=>' ( block | expr )
pattern          ::= [ '-' ] INT [ ( '..' | '..=' ) [ '-' ] INT ] | FLOAT | STR | 'true' | 'false' | '()'
                   | IDENT | '_'
try_expr         ::= 'try' block 'catch' '(' IDENT ')' block
closure_lit      ::= '{' [ param_list ] '=>' { statement_sep } [ expr ] '}'
param_list       ::= IDENT { ',' IDENT } [ ',' ]
```

Notes: `for` range bounds parse as expressions up to `..`/`..=` (which are postfix-range tokens, not binary
operators). Closure literals are recognized by lookahead: `{ => ... }` and `{ a, b => ... }` are closures;
other `{ ... }` are block expressions. Newlines before a leading `.` are skipped for method chains only.
