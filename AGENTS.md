# Working on bloodscript

An embeddable scripting language written in Blood 0.0.25. `PLAN.md` is the spec: read it first and
follow its decisions. If one proves impossible, change `PLAN.md` in the same commit and say why.

## Blood

- Toolchain: `~/.local/blood/blood` (add `~/.local/blood` to `PATH`).
- Blood is not Rust. Before writing code read `~/.local/blood/share/skill/SKILL.md`; look things up in
  `~/.local/blood/share/skill/references/{language,traps,errors}.md` and with `blood guide <topic>`.
- `spikes/embedding` has working examples of the host-function ABI and nested in-place stores. Copy
  those patterns. `match` cannot mutate a payload: take it out with `std.mem.replace`, edit, put it back.
- Never leave backup `.blood` files in a source directory; they all get compiled.

## Rules

- The library stays `caps: []`, with no FFI and no `Unsafe`. `cli/` and `examples/embed/` run host programs; library `run_with_host` only calls the abstract `Host` service (`needs { Host }`) supplied by callers.
- No script may trap the host. Use checked arithmetic, bounds checks and char-boundary checks, and
  report a script error with line and column.
- Script calls never recurse on the host stack. Parser recursion has a depth limit.
- Tests assert exact values and error positions. Never weaken, skip or delete a test to get a pass,
  and never special-case a test input.
- No temp files or temp dirs, `/tmp` included. Test in memory; put scratch files in `.work/` (ignored by git).
- No stubs or TODOs presented as finished. Record known gaps under "Status" in `PLAN.md`.

## Commits

- Gate for every commit: `blood check`, `blood lint` and `blood test` all clean.
- One logical change per commit, subject `feat:` / `fix:` / `refactor:` / `test:` / `docs:`. Push to
  `origin main` after each commit. Never force-push, amend pushed commits or rewrite history.
- No AI attribution of any kind: no `Co-Authored-By`, no "Generated with".
- The repo is public: no secrets, personal data or absolute home paths in committed files.
- Commit only inside this repository, and do not change git configuration.
