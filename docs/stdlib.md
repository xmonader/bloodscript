# Standard library reference

All built-ins live in the pure library (`caps: []`), need no imports and are resolved at compile time.
Calling one with the wrong argument count is a compile error; type, range, bounds, string-length,
step and memory failures are positioned script errors. Built-in names (and higher-order method names)
are NOT reserved for user functions: a user `fn` (global or nested), local function variable or host
native with the same name shadows the built-in on **free calls** in its scope (`sum(xs)` or `len(x)`).
Method calls `x.f(...)` always use the higher-order or built-in method `f` for receivers that have one
(`[1, 2].sum()` and `x.len()` still use the built-ins even if a user `sum` or `len` exists).

Method and free-call forms both work: `s.trim()` and `trim(s)` are the same call (`receiver` below is the
first argument in free calls). Most built-ins are **pure**: they return a new value and leave their
arguments unchanged. The only mutating built-ins are `push`, `pop`, `insert` and `remove` on a place
receiver (a variable or nested field/index path, e.g. `a.push(1)` or `m.items.push(1)`), which modify
that place in place. Calling those on a non-place value computes on a temporary value.

String `.len()` and string indexing/slicing count **characters** (Unicode code points), not bytes; `max_string_len`
budgets string **bytes**. Map keys are strings and stored sorted by key, so `keys()`, `values()`,
`entries()` and `for k, v in m` iterate in sorted key order and `json_stringify` emits sorted keys.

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

## Strings

| Name | Result and edge rules |
|---|---|
| `s.split(sep)` | Array of strings split on non-empty string `sep` (`"a,b,"` gives `["a", "b", ""]`); `sep == ""` gives array of single-character strings. |
| `arr.join(sep)` | Concatenates array of strings with `sep` between them; non-string element is a script error. |
| `s.trim()` | New string without leading/trailing whitespace (`std.text.trim`). |
| `s.upper()`, `s.lower()` | Unicode upper/lower case conversion. |
| `s.replace(from, to)` | Replaces non-overlapping occurrences of non-empty `from` with `to`; output checked against `max_string_len` and memory before allocating. Empty `from` is a script error. |
| `s.find(sub)` | Character index of first occurrence of string `sub`, or `-1` if absent (`sub == ""` gives `0`). Shares `find` name with array HOF `find` and dispatches by receiver type at run time. |
| `s.starts_with(p)`, `s.ends_with(sfx)` | Boolean prefix/suffix test. |
| `s.repeat(n)` | Concatenates `s` `n` times (`n` integer `>= 0`); length and memory checked before allocating. |
| `s.pad_left(width[, pad])`, `s.pad_right(width[, pad])` | Pads with characters of `pad` (default `" "`, must be non-empty, cycled) until string has `width` characters; if already `>= width` returns unchanged. |
| `s.chars()` | New array of 1-character strings in order. |
| `s.lines()` | Lines split on `\n`, dropping one trailing `\r` per line and no trailing empty line after a final `\n` (`""` gives `[]`). |
| `s.parse_int()` | Decimal `i64` after trimming whitespace; malformed or overflow string raises `"cannot parse integer from string"`. |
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
```

```out
6
éllo
xyxab
7.0
HÉLLO
```

## Arrays and maps

| Name | Result and edge rules |
|---|---|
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
```

```out
[3, 1, 4, 5]
[9, 16, 25]
14
#{"a": 10, "b": 2, "c": 3}
#{"a": 2, "b": 6, "c": 10}
#{"even": [2, 4], "odd": [1, 3]}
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
| `format(x, decimals)` | Fixed-decimal string. `decimals` integer `0..=18`. Int input pads exact digits with `.` and zeros (no `2^53` loss); float input rounds half away from zero. Also method `x.format(d)`. |
| `format(tpl, ...args)` | Template string formatter: `{}` inserts `to_string` of next argument (strings inserted raw), `{{` and `}}` emit literal braces. Too few, too many or malformed `{}` placeholders are script errors. Method `tpl.format(...)` works too. |

```bs
print(format("{} costs {}", "book", format(19.5, 2)))
print(format("{{x}} = {}", 3))
print((-2.5).round())
print(7.floor())
```

```out
book costs 19.50
{x} = 3
-3.0
7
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
- `json_stringify(value)` produces compact JSON with sorted object keys and minimal separators (no
  spaces). `()` becomes `null`; finite `Float`s keep a decimal point (e.g. `1.0`); strings escape control
  characters (`\u00XX`) and quotes/backslashes. Non-finite floats (NaN/inf), functions and handles cannot
  be represented and raise positioned script errors; nesting beyond `min(max_value_depth, 128)` is a
  limit error.

```bs
let v = json_parse("{\"b\": [1, 2.5, null, true], \"a\": \"hi\\n\"}")
print(json_stringify(v))
print(v["b"][2] == ())
print(try { json_parse("{bad}") } catch (e) { "caught json error" })
```

```out
{"a":"hi\n","b":[1,2.5,null,true]}
true
caught json error
```
