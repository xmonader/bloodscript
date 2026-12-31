# Standard library reference

All built-ins live in the pure library (`caps: []`), need no imports and are resolved at compile time.
Calling one with the wrong argument count is a compile error; type, range, bounds, string-length,
step and memory failures are positioned script errors. Built-in names (and higher-order method names)
are NOT reserved for user functions: a user `fn` (global or nested), local function variable or host
native with the same name shadows the built-in on **free calls** in its scope (`sum(xs)` or `len(x)`).
Method calls `x.f(...)` always use the higher-order or built-in method `f` for receivers that have one
(`[1, 2].sum()` and `x.len()` still use the built-ins even if a user `sum` or `len` exists).

**Later additions** (`ord`, `chr`, the `is_*` tests, `trim_start`, `trim_end`, `rfind`, `split_once`,
`to_radix`, and the others marked *(added)* below) never take a name away from a script that already uses it:
they can name constants and variables, a map holding a function under such a name still calls its own field
(`m.ord(1)`), and a user `fn` or host native of that name keeps both free calls and method calls. Because the
receiver may be such a map, a wrong argument count in *method* form is a catchable run-time error for these
names (free calls still fail to compile).

Method and free-call forms both work: `s.trim()` and `trim(s)` are the same call (`receiver` below is the
first argument in free calls). Most built-ins are **pure**: they return a new value and leave their
arguments unchanged. The only mutating built-ins are `push`, `pop`, `insert` and `remove` on a place
receiver (a variable or nested field/index path, e.g. `a.push(1)` or `m.items.push(1)`), which modify
that place in place. Calling those on a non-place value computes on a temporary value.

String `.len()` and string indexing/slicing count **characters** (Unicode code points), not bytes; `max_string_len`
budgets string **bytes**. Map keys are strings stored sorted by key, hash-free (`ScriptMap`: a single sorted `Vec` up to 32 entries, B+ tree above,
no hashing so hash flooding cannot occur), so `keys()`, `values()`, `entries()` and `for k, v in m`
iterate in sorted key order and `json_stringify` emits sorted keys. Map insert, remove, key assignment
and `m[k] += 1` do `O(log n)` search and bounded leaf moves regardless of map size.

## Core built-ins

| Name (method args) | Result and edge rules |
|---|---|
| `len` (`x.len()`) | Characters for strings, element count for arrays and entries count for maps. |
| `push` (`a.push(v)`, `s.push(t)`) | Appends in place on a place array/string; returns `()`. Checks item limits and memory headroom first. |
| `pop` (`a.pop()`) | Removes and returns last element in place; script error `"pop on empty array"` on empty. |
| `insert` (`a.insert(i, v)`, `m.insert(k, v)`) | Array: insert at integer index `0 <= i <= a.len()` (returns `()`). Map: set string key (returns `()`). |
| `remove` (`a.remove(i)`, `m.remove(k)`) | Removes in place and returns removed value. Missing index/key is a script error. |
| `contains` (`x.contains(v)`) | Array: value equality; map: string key membership; string: substring. (`in` operator sugar.) |
| `keys`, `values` | New array of sorted keys / values for a map (error on other receivers). |
| `to_string` (`x.to_string()`) | Top-level display string (strings unquoted at top level, quoted inside containers; `$$` escapes `$` inside nested strings). |
| `type_of` (`x.type_of()`) | One of `"unit"`, `"int"`, `"float"`, `"bool"`, `"string"`, `"array"`, `"map"`, `"function"`, `"handle"`. |
| `to_int`, `to_float` | Numeric conversion. `to_int` on NaN, infinity or outside `i64` range is a script error (never traps or clamps). `parse_int` parses strings. |
| `get` (`m.get(k)` or `m.get(k, d)`) | Map value for string key `k`; default `d` when absent (default `()` for 1-arg form). Never inserts. |
| `has` (`m.has(k)`) | `true` iff string key `k` exists in map `m`. |
| `assert(cond[, message])` *(added)* | Returns `()` when `cond` is `true`; `false` raises a catchable error `"assertion failed"` or `"assertion failed: MESSAGE"` at the call. A non-bool condition or non-string message is an error. |

```bs
assert(1 + 1 == 2)
print(try { assert([].len() > 0, "need items") } catch (e) { e.message })
```

```out
assertion failed: need items
```

## Strings

| Name | Result and edge rules |
|---|---|
| `s.split(sep)` | Array of strings split on non-empty string `sep` (`"a,b,"` gives `["a", "b", ""]`); `sep == ""` gives array of single-character strings. |
| `arr.join(sep)` | Concatenates array of strings with `sep` between them; non-string element is a script error. |
| `s.trim()` | New string without leading/trailing ASCII whitespace. |
| `s.trim_start()`, `s.trim_end()` *(added)* | Like `trim` on one side only (ASCII whitespace). |
| `s.ord()`, `chr(n)` *(added)* | Code point of a one-character string (else error); the one-character string for code point `n` (surrogates and values outside `0..=0x10FFFF` are errors). |
| `s.is_digit()` *(added)* | ASCII `0`-`9`. All `is_*` string tests are `true` only for a non-empty string whose every character qualifies. |
| `s.is_alpha()`, `s.is_alnum()`, `s.is_space()` *(added)* | Unicode alphabetic, alphanumeric and whitespace (so `is_space` accepts more than `trim` removes). |
| `s.is_upper()`, `s.is_lower()` *(added)* | Unicode simple case mappings: an upper (lower) character maps to another character in lower (upper) case only. Digits, spaces and unmapped letters such as `ß` are neither. |
| `s.rfind(sub)` *(added)* | Character index of the last occurrence, or `-1` (`sub == ""` gives the length). |
| `s.split_once(sep)` *(added)* | `[before, after]` around the first occurrence, or `()` if absent. |
| `s.upper()`, `s.lower()` | Unicode upper/lower case conversion. |
| `s.replace(from, to)` | Replaces non-overlapping occurrences of non-empty `from` with `to`; output checked against `max_string_len` and memory before allocating. Empty `from` is a script error. |
| `s.find(sub)` | Character index of first occurrence of string `sub`, or `-1` if absent (`sub == ""` gives `0`). Shares `find` name with array HOF `find` and dispatches by receiver type at run time. |
| `s.starts_with(p)`, `s.ends_with(sfx)` | Boolean prefix/suffix test. |
| `s.repeat(n)` | Concatenates `s` `n` times (`n` integer `>= 0`); length and memory checked before allocating. |
| `s.pad_left(width[, pad])`, `s.pad_right(width[, pad])` | Pads with characters of `pad` (default `" "`, must be non-empty, cycled) until string has `width` characters; if already `>= width` returns unchanged. |
| `s.chars()` | New array of 1-character strings in order. |
| `s.lines()` | Lines split on `\n`, dropping one trailing `\r` per line and no trailing empty line after a final `\n` (`""` gives `[]`). |
| `s.parse_int()` | Decimal `i64` after trimming whitespace; malformed or overflow string raises `"cannot parse integer from string"`. |
| `s.parse_int(radix)` | Same in base `radix` (`2..=36`), either letter case, optional `+`/`-` sign, no `0x` prefix; overflow is an error. |
| `n.to_radix(radix)` *(added)* | Lowercase digits of integer `n` in base `2..=36`, with a leading `-` if negative. |
| `s.parse_float()` | `f64` after trimming whitespace; malformed or non-finite raises a positioned script error. |
| `s.reverse()` | Characters in reverse order (new string). Also works on arrays. |
| `s.slice(a[, b])`, `a.slice(a[, b])` | Half-open character or element slice (`a..b`, `b` defaults to length). Bounds must be non-negative integers with `0 <= a <= b <= len`, else script error. |
| `s[i]` / `s[i..j]` syntax | Same character rules as `slice`; `s[i]` returns a 1-character string and errors when out of range. |

```bs
let s = "Héllo 😀 World"
print(s.find("😀"))
print(s.slice(1, 5))
print("ab".pad_left(5, "xy"))
print("3.5".parse_float() * 2)
print("héllo".upper())
print(chr("a".ord() + 1))
print("key=a=b".split_once("="))
print("ff".parse_int(16) + 255.to_radix(2).len())
```

```out
6
éllo
xyxab
7.0
HÉLLO
b
["key", "a=b"]
263
```

## Arrays and maps

| Name | Result and edge rules |
|---|---|
| `a.take(n)`, `a.skip(n)` *(added)* | New array of the first `n` elements, or of all but the first `n`; `n >= 0`, and past the end is fine. |
| `a.chunks(n)` *(added)* | New array of consecutive slices of length `n >= 1`; the last may be shorter (`[]` gives `[]`). |
| `x.is_empty()` *(added)* | `true` for a string, array or map with no characters, elements or entries. |
| `a.concat(b)` | New array with elements of `a` then `b`. |
| `a.reverse()` | New array with elements in reverse order. |
| `a.index_of(v)` | Index of first element equal (`==`) to `v`, or `-1`. |
| `a.zip(b)` | New array of `[a[i], b[i]]` pairs up to `min(a.len(), b.len())`. |
| `a.enumerate()` | New array of `[i, a[i]]` pairs. |
| `a.flatten()` | One-level flatten: array elements contribute their items; scalar elements are kept in place. |
| `a.unique()` | New array of distinct elements (`==`) in first-seen order; `O(n^2)` work pre-charged in steps. |
| `a.min()`, `a.max()` | Minimum/maximum element under sort order (numbers mixed int/float exact, strings by code point, bools `false < true`); `()` on empty array. Mixed incomparable types are script errors. |
| `min(a, b)`, `max(a, b)` | Two-number form (`i64`/`f64` compared exactly without rounding at `2^53`); preserves winning value's type. |
| `a.sum()` | Sum of numbers: integer `i64` checked sum when all elements are ints (overflow is a script error), `f64` if any float; `0` on empty array. |
| `a.first()`, `a.last()` | First/last element, or `()` on an empty array. |
| `a.sort()`, `a.sort_by(cmp)` | New sorted array, original unchanged. Natural `sort` compares numbers, strings or bools; `sort_by` callback `(a, b) -> int` uses `<0`, `0`, `>0` and must be consistent to order cleanly. |
| `a.sort_desc()` | New array sorted descending (numbers, strings, bools via bottom-up merge sort, `O(n log n)` real and charged work). |
| `a.fill(v)` | New array of the same length filled with copies of `v` (does not mutate `a`). |
| `a.group_by(cb)` | Map from string keys (`cb(x)` must return a string) to arrays of original elements in input order. |
| `m.merge(other)` | New map with entries of `m` overridden by entries of `other`. |
| `m.entries()` | New array of `[key, value]` pairs in sorted key order. |
| `m.map_values(cb)` | New map with same keys and `cb(value)` values (callback arity 1). |
| `m.filter(cb)` | On a map: new map of entries where `cb(value)` returns `true` (arity 1). On an array: new array of elements where `cb(x)` is `true`. |

### Higher-order array methods added later (callbacks take one element)

| Name | Result and edge rules |
|---|---|
| `a.count(cb)` *(added)* | How many elements `cb` returns `true` for. |
| `a.flat_map(cb)` *(added)* | Concatenation of the arrays `cb` returns (a non-array result is an error). |
| `a.find_index(cb)` *(added)* | Index of the first element `cb` returns `true` for, or `-1`. |
| `a.sort_by_key(cb)` *(added)* | New array sorted by key, stable; `cb` runs once per element and keys order like `sort`. |
| `a.min_by(cb)`, `a.max_by(cb)` *(added)* | The element with the smallest or largest key (the first one on ties), `()` on an empty array. |
| `a.partition(cb)` *(added)* | `[matching, rest]`, both in input order. |

```bs
let words = ["ccc", "a", "bb", "d"]
print(words.sort_by_key({ w => w.len() }))
print([words.min_by({ w => w.len() }), words.max_by({ w => w.len() })])
print(words.partition({ w => w.len() > 1 }))
print([words.count({ w => w < "c" }), words.find_index({ w => w == "bb" })])
print([1, 2].flat_map({ n => [n, n * 10] }))
```

```out
["a", "d", "bb", "ccc"]
["a", "ccc"]
[["ccc", "bb"], ["a", "d"]]
[2, 2]
[1, 10, 2, 20]
```

### Higher-order array methods (VM frames, no host recursion)

`map(cb)`, `filter(cb)`, `reduce(init, cb)` (`cb(acc, x)` arity 2), `each(cb)`, `any(cb)`, `all(cb)`,
`find(cb)` (returns matching element or `()` if none), `sort()`, `sort_by(cmp)` (`cmp(a, b)` returns integer).
Callbacks run as VM script frames: they may throw, return early or call higher-order methods themselves.
`map`, `filter`, `sort`, `sort_by` and `group_by` return new collections and never modify the input array.
Callbacks receive one value argument (index is not passed to `map`/`filter`; use `enumerate` first if needed).

```bs
let a = [3, 1, 4, 1, 5]
print(a.unique())
print(a.map({ x => x * x }).filter({ y => y > 4 }))
print(a.reduce(0, { acc, x => acc + x }))
let m = #{ b: 2, a: 1 }
print(m.merge(#{ a: 10, c: 3 }))
print(#{ a: 1, b: 3, c: 5 }.map_values({ v => v * 2 }))
print([1, 2, 3, 4].group_by({ x => if x % 2 == 0 { "even" } else { "odd" } }))
print([1, 2, 3, 4, 5].skip(1).take(3).chunks(2))
print([].is_empty())
```

```out
[3, 1, 4, 5]
[9, 16, 25]
14
#{"a": 10, "b": 2, "c": 3}
#{"a": 2, "b": 6, "c": 10}
#{"even": [2, 4], "odd": [1, 3]}
[[2, 3], [4]]
true
```

## Numbers

| Name | Result and edge rules |
|---|---|
| `abs(x)` | Absolute value; `abs(i64::MIN)` is a script error `"integer overflow"`. |
| `min(a, b)`, `max(a, b)` | Numeric min/max (or 1-arg array form above). |
| `clamp(x, lo, hi)` | Clamps `x` to `[lo, hi]` (numeric, mixed int/float ok). `lo > hi` or NaN bounds are script errors. |
| `floor(x)`, `ceil(x)`, `round(x)` | Integer input returned unchanged (`Int`); float input returns `Float`. `round` ties away from zero (`2.5 -> 3.0`, `-2.5 -> -3.0`). |
| `sqrt(x)` | `f64` square root; negative input yields IEEE `NaN` (compare `r != r` to test NaN). |
| `pow(x, y)` | `f64` `x^y` (IEEE rules for domain/overflow). |
| `sin(x)`, `cos(x)`, `tan(x)` | `f64` trig functions on radians. |
| `log(x)` | Natural logarithm (`ln`); non-positive domains follow IEEE (`log(1) == 0.0`). |
| `PI` *(added)* | The constant 3.141592653589793. A variable, `const` or function named `PI` shadows it; assigning to the built-in is a compile error. |
| `exp(x)`, `log2(x)`, `log10(x)` *(added)* | `f64` results; non-positive logarithm arguments follow IEEE. |
| `asin(x)`, `acos(x)`, `atan(x)`, `atan2(y, x)` *(added)* | `f64` inverse trig in radians; `asin`/`acos` outside `[-1, 1]` give `NaN`. |
| `trunc(x)` *(added)* | Rounds towards zero; like `floor`, an integer is returned unchanged and a float gives a `Float`. |
| `sign(x)` *(added)* | `-1`, `0` or `1` for an integer; a `Float` for a float, keeping signed zero and `NaN`. |
| `is_nan(x)` *(added)* | `true` only for a float `NaN`. |
| `format(x, decimals)` | Fixed-decimal string. `decimals` integer `0..=18`. Int input pads exact digits with `.` and zeros (no `2^53` loss); float input rounds half away from zero. Also method `x.format(d)`. |
| `format(tpl, ...args)` | Template string formatter: `{}` inserts `to_string` of next argument (strings inserted raw), `{{` and `}}` emit literal braces. Too few, too many or malformed `{}` placeholders are script errors. Method `tpl.format(...)` works too. |

```bs
print(format("{} costs {}", "book", format(19.5, 2)))
print(format("{{x}} = {}", 3))
print((-2.5).round())
print(7.floor())
print([sign(-8), trunc(-2.7), log10(1000), atan2(0, 1), is_nan(sqrt(-1))])
print(format(PI * 2 * 2, 3))
```

```out
book costs 19.50
{x} = 3
-3.0
7
[-1, -2.0, 3.0, 0.0, true]
12.566
```

## JSON

- `json_parse(text)` parses a complete JSON text (leading/trailing JSON whitespace allowed, trailing
  non-whitespace is an error). Mapping: JSON object -> bloodscript map (string keys sorted, duplicate keys
  last-wins), JSON array -> array, JSON number -> `Int` when integer token fits `i64` else `Float`
  (non-finite float overflow is a parse error), JSON string -> string (full escapes `\" \\ \/ \b \f \n \r \t`
  and `\uXXXX` including surrogate pairs), JSON `true`/`false` -> bool, JSON `null` -> unit `()`.
  Parse errors are catchable script errors whose `line`/`col` are **1-based line/column inside the JSON text**
  and whose message contains `"json parse error: ... (at line L, col C)"`. Nesting is capped at
  `min(max_value_depth, 128)` and depth/string/memory limits are checked before allocation.
- `json_stringify(value[, indent])`: `indent` is an integer `0..=16`. A positive value puts every element
  and entry on its own line, indented by that many spaces per level, with `": "` after keys (empty
  containers stay `[]` and `{}`). Without it, or with `0`, it produces compact JSON with sorted object keys and minimal separators (no
  spaces). `()` becomes `null`; finite `Float`s keep a decimal point (e.g. `1.0`); strings escape control
  characters (`\u00XX`) and quotes/backslashes. Non-finite floats (NaN/inf), functions and handles cannot
  be represented and raise positioned script errors; nesting beyond `min(max_value_depth, 128)` is a
  limit error.

```bs
let v = json_parse("{\"b\": [1, 2.5, null, true], \"a\": \"hi\\n\"}")
print(json_stringify(v))
print(v["b"][2] == ())
print(try { json_parse("{bad}") } catch (e) { "caught json error" })
print(json_stringify(#{ a: [1, 2], b: #{} }, 2))
```

```out
{"a":"hi\n","b":[1,2.5,null,true]}
true
caught json error
{
  "a": [
    1,
    2
  ],
  "b": {}
}
```

## Regular expressions

Each works as a call or a method on the text: `regex_match(s, pat)` or `s.regex_match(pat)`. Positions
(`start`, `end`) count characters.

| Built-in | Result |
|---|---|
| `regex_match(s, pat)` | `true` if `pat` matches anywhere in `s` (anchor with `^` and `$` for the whole text). |
| `regex_find(s, pat)` | The first match as `#{text, start, end, groups}`, or `()`. `groups` has one item per capture group: a string, or `()` for a group that took no part. |
| `regex_find_all(s, pat)` | Array of all non-overlapping matches, in order. |
| `regex_replace(s, pat, rep)` | `s` with every match replaced. In `rep`, `$0` is the match, `$1`..`$9` a group (empty if unset) and `$$` a dollar sign. |
| `regex_split(s, pat)` | The text between matches: one more string than there are matches. Groups are not included. |

Syntax: literals, `.` (any but newline), `[...]` and `[^...]`, `\d \w \s \D \W \S` and `\b \B` (ASCII), `^ $`
(start and end of the text), `|`, `(...)`, `(?:...)`, `* + ? {n} {n,} {n,m}` (add `?` for lazy), escaped
punctuation, `\n \t \r`, and a leading `(?i)` (ASCII case-insensitive). Backreferences, lookaround, named
groups and POSIX classes are not supported.

A backslash in a script string is written twice (`"\\d+"`), and so is a dollar sign (`"$$"`), since `\`
and `$` mean something in string literals. A replacement that must produce a dollar sign therefore reads
`"$$$$"` in source.

Limits: the pattern is at most 4,096 bytes and compiles to at most 10,000 instructions, with at most 64
groups nested at most 64 deep and repeat counts up to 100,000. Exceeding the first two, or the step, memory
or string limits, ends the script and cannot be caught. A malformed pattern is a catchable error at the
call, `invalid regex at character N: MESSAGE`; a malformed replacement is
`invalid replacement at character N: MESSAGE`. See [security.md](security.md) for how matching is charged.

```bs
let line = "2024-03-01 WARN disk=91% (sda1)"
let m = line.regex_find("disk=(\\d+)%")
print(m.text, m.groups[0], m.start)
for w in "a1, b22".regex_find_all("[a-z](\\d+)") { print(w.groups[0]) }
print("x  y   z".regex_replace("\\s+", " "))
print("cost: 5".regex_replace("\\d+", "$$$$$$0"))
print("k=v; a=b".regex_split("\\s*;\\s*"))
print(try { "a".regex_match("(a") } catch (e) { e.message })
```

```out
disk=91% 91 16
1
22
x y z
cost: $5
["k=v", "a=b"]
invalid regex at character 0: missing )
```

## Dates and times (UTC)

A time is a number of **seconds** since `1970-01-01T00:00:00Z`, an int or a float, so the CLI's `now()`
works directly. All calendar maths is UTC on the proleptic Gregorian calendar, years 0001 to 9999.

| Built-in | Result |
|---|---|
| `format_time(t, fmt)` | The time as text. |
| `parse_time(text, fmt)` | The time in seconds: an int when it has no milliseconds, else a float. |
| `time_parts(t)` | `#{year, month, day, hour, minute, second, ms, weekday, yearday}`; `weekday` 0 is Monday, `yearday` 1 is January 1. |
| `time_from_parts(map)` | The time of `#{year, month, day}` with optional `hour`, `minute`, `second`, `ms` (all ints). `weekday` and `yearday` are ignored, so a `time_parts` result can be passed back; any other key is an error. |

Format codes: `%Y` year (4 digits), `%y` (2 digits; parsed as 1969 to 2068), `%m %d %H %M %S` (2 digits),
`%L` milliseconds (3), `%j` day of year (3), `%a %A` weekday name, `%b %B` month name (English), `%F` for
`%Y-%m-%d`, `%T` for `%H:%M:%S`, `%z` zone and `%%`. `format_time` writes `%z` as `+0000`; `parse_time`
accepts `Z`, `+HH:MM` or `-HHMM` there and converts to UTC. Parsing is strict: fixed widths, the whole
text used, year, month and day required, and a weekday or day of year in the text must match the date.

Float seconds are rounded **down** to the millisecond, so no result shows a later time than `t`; a float
written to the millisecond keeps it (`1.001` has `ms` 1).

NaN, infinity, times outside the supported years, bad formats and text that does not parse are catchable
errors at the call, such as `invalid time format at character 1: unknown format code %Q` and
`cannot parse time at character 5: month: 13 is out of range 1 to 12`.

```bs
let t = parse_time("2024-02-29 12:30:00", "%F %T")
print(t, format_time(t, "%A %d %B %Y"))
let p = time_parts(t + 86400)
print(p.month, p.day, p.weekday)
print(time_from_parts(#{ year: 2024, month: 1, day: 1 }))
print(parse_time("2024-01-01T01:00:00.250+01:00", "%FT%T.%L%z"))
print(try { format_time(t, "%Q") } catch (e) { e.message })
```

```out
1709209800 Thursday 29 February 2024
3 1 4
1704067200
1704067200.25
invalid time format at character 0: unknown format code %Q
```

## CLI host natives (only in the `bloodscript` CLI or a host that registers them)

These functions are **not** part of the pure library's built-ins. The `bloodscript` CLI registers them
on its engine before compiling (`Engine.register_host` / `Engine.register_host_range`), so they are
available in CLI scripts (`file.bs`, `-e`, `-`, and the REPL). In embedded library scripts compiled with a
plain `Engine` they are unknown functions (compile error). Host functions are service-backed: a host that
registers equivalents runs them with `Engine.run_with_host` and supplies a `bloodscript.Host` layer.

General error rules:
- All argument-count violations are **compile errors** (range message `"wrong arity for 'NAME': expected MIN..MAX, got N"`).
- Type mismatch on arguments raises a **catchable** script error at the call site with message
  `"native 'NAME' argument K must be a string"` or `"... must be an integer"` (`K` is 1-based).
- Filesystem, process and standard-input **I/O failures are catchable** script errors whose position is
  the native call site (`e.message`, `e.line`, `e.col` in `catch (e)`).
- VM limits (step, memory, `max_string_len`, value nesting) are never catchable; oversized results from
  `read_file` or `run` hit string/memory limits rather than truncating.

| Native (arity range) | Returns | Exact result and error behavior |
|---|---|---|
| `print(v1, ...)` (`0..64` args) | `()` | Prints `to_string`/display form of every argument separated by one space `" "`, followed by newline, in one stdout write. `print()` prints just `"\n"`. Strings print raw (unquoted) at top level; strings inside arrays/maps print quoted. Raises catchable `"print failed"` on stdout write error. |
| `eprint(v)` (`1` arg) | `()` | Prints display form plus newline to stderr (via `Stdio.eprintln`). |
| `input()` / `input(prompt)` (`0..1` args) | string or `()` | If `prompt` given: must be a string (else arg type error); writes prompt to stdout **without** newline before reading (catchable `"input prompt write failed"` on write error). Reads one line from stdin and strips trailing `\n` and one preceding `\r`. Returns the line string (including a final partial line at EOF without newline), or `()` when input is immediately at EOF with no bytes. Catchable `"input failed"` on stdin read error. |
| `args()` (`0` args) | array of strings | Arguments after the script file name (e.g. `bloodscript s.bs a b` gives `["a", "b"]`; for `-` also after `-`). `[]` when none. Always a fresh array. |
| `env(name)` (`1` arg) | string or `()` | Value of environment variable `name` (must be a string), or `()` if unset. |
| `exit(code)` (`1` arg) | never returns | `code` must be an integer (non-integer raises catchable arg type error). Otherwise raises a script error with `exit_code` set that is **never catchable** by script `try/catch`, ending the script immediately. CLI process exits with `code` modulo 256 in `0..255`. |
| `read_file(path)` (`1` arg) | string | Reads whole UTF-8 file. Catchable errors: `"read_file failed for 'PATH'"` (missing, permission, I/O) or `"read_file file is not UTF-8: 'PATH'"`. Result is checked against VM string/memory limits. |
| `write_file(path, content)` (`2` args) | `()` | Atomically writes `content` string to `path` (both strings). Catchable `"write_file failed for 'PATH'"` on failure. |
| `append_file(path, content)` (`2` args) | `()` | Appends to existing UTF-8 file by reading it and writing old+new (creates if missing). Catchable errors: `"append_file stat failed for 'PATH'"`, `"append_file read failed for 'PATH'"`, `"append_file existing file is not UTF-8: 'PATH'"`, `"append_file write failed for 'PATH'"`, or `"append_file result exceeds 128MB host limit"` (catchable script error, not a limit error). |
| `list_dir(path)` (`1` arg) | array of strings | Entry names in `path` (sorted by name on default filesystem; `.` and `..` excluded). Catchable `"list_dir failed for 'PATH'"` on failure. |
| `exists(path)` (`1` arg) | bool | `true` if an entry exists at `path`, else `false`. Catchable `"exists failed for 'PATH'"` on stat error. |
| `make_dir(path)` (`1` arg) | `()` | Creates directory `path` and any missing parents (`mkdir -p`). Catchable `"make_dir failed for 'PATH'"` on failure. |
| `remove_file(path)` (`1` arg) | `()` | Removes file at `path` via `Fs.remove`. Catchable `"remove_file failed for 'PATH'"` on I/O error. |
| `run(cmd)` (`1` arg form of `1..2`) | map | `cmd` string passed to system shell (`std.sys.shell_command`). Returns `#{ stdout: str, stderr: str, code: int, ok: bool }`. `code` is child exit code, `-signal` if killed by signal, or `-1` if unknown; `ok` is `true` iff `code == 0`. **Non-zero exit is not an error** — inspect `code`/`ok`. Spawn failure raises catchable `"run failed to spawn process"`. |
| `run(program, args)` (`2` arg form of `1..2`) | map | Executes `program` directly with `args` array elements as separate argv strings (`std.sys.command` + `std.sys.arg`) — **never invokes a shell** (no quoting, globbing, `$VAR` or `$(...)` expansion). `args` must be array of strings else catchable `"run argument list must be an array of strings"`. Result map and spawn-error behavior identical to `run(cmd)` (spawn error message `"run failed to start program 'PROG'"`). |
| `now()` (`0` args) | float | Current wall-clock time in seconds since Unix epoch (`1970-01-01T00:00:00Z`) as `f64` (`wall_ns / 1_000_000_000.0`). |
| `sleep(ms)` (`1` arg) | `()` | Sleeps for integer `ms` milliseconds. Negative `ms` raises catchable `"sleep requires non-negative milliseconds"`; non-integer raises arg type error. |
| `random(n)` (`1` arg) | int | Uniform integer `r` with `0 <= r < n` via rejection sampling. `n` must be positive integer else catchable `"random expects a positive integer bound"` (or arg type error). |
| `rand_float()` (`0` args) | float | Uniform `f64` in `[0.0, 1.0)` from random 64-bit word. |
| `is_dir(path)`, `is_file(path)` (`1` arg) | bool | Whether `path` is a directory / a regular file, following symlinks; `false` when nothing is there. Catchable `"is_dir failed for 'PATH'"` / `"is_file failed for 'PATH'"` when the file system cannot say. |
| `rename(from, to)` (`2` args) | `()` | Renames or moves a file or directory, replacing a file at `to`. Catchable `"rename failed for 'FROM'"`. |
| `cwd()` (`0` args) | string | The current working directory. |
| `path_join(part, ...)` (`1..16` args) | string | Joins parts with `/`; an absolute part starts over. |
| `path_dir(p)`, `path_base(p)` (`1` arg) | string | Everything before / after the last `/`. |
| `path_ext(p)` (`1` arg) | string | The extension with its dot (`".gz"` for `a.tar.gz`), or `""`; `.bashrc` has none. |
| `path_normalize(p)` (`1` arg) | string | Collapses `.`, `..` and repeated `/` in the text alone, without looking at the file system; `""` becomes `"."`. |

The `path_*` helpers touch no files, follow POSIX `posixpath` rules and take at most 65,536 bytes of
text. `is_dir`, `is_file`, `rename`, `cwd` and the `path_*` names give way to a script's own `fn` or
variable of the same name, and are free calls only (`x.path_base()` is a field call).

The CLI also runs without a default step limit (`max_steps = u64::MAX`, 256 MiB default `max_memory`) for
your own scripts; pass `--max-steps N` and `--max-memory N` to restrict untrusted CLI runs.

```bs
print("values:", 1, 2.5)
let r = run("echo", ["a", "b"])
print(r.stdout.trim() == "a b")
print(try { run("echo", [1]) } catch (e) { e.message })
```

```out
values: 1 2.5
true
run argument list must be an array of strings
```

```bs
let p = path_join("logs", "app", "../web/access.log.1")
print(path_normalize(p), path_dir(p), path_base(p), path_ext(p))
print(is_dir("/"), is_file("/"), is_file("no/such/file"))
```

```out
logs/web/access.log.1 logs/app/../web access.log.1 .1
true false false
```
