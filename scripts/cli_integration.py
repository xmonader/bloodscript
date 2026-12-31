#!/usr/bin/env python3
"""End-to-end CLI checks against a built bloodscript binary (scratch only under .work/)."""
import os
import pathlib
import shutil
import subprocess
import sys

BIN = pathlib.Path(sys.argv[1]).resolve() if len(sys.argv) > 1 else pathlib.Path(".work/bs").resolve()
ROOT = pathlib.Path(__file__).resolve().parent.parent
WORK = ROOT / ".work" / "cli-it"


def run(args, inp=None, env=None, cwd=None, exe=None):
    cmd = [str(exe or BIN)] + [str(a) for a in args]
    p = subprocess.run(cmd, input=inp, capture_output=True, text=True, env=env, cwd=str(cwd or ROOT), timeout=30)
    return p.returncode, p.stdout, p.stderr


def check(cond, label, detail=""):
    if not cond:
        print(f"CLI integration FAILED: {label}\n{detail}", file=sys.stderr)
        sys.exit(1)


def main():
    if WORK.exists():
        shutil.rmtree(WORK)
    (WORK / "sub").mkdir(parents=True)

    check(run(["--version"])[1] == "bloodscript 0.6.0\n", "--version output", str(run(["--version"])))
    rc, out, _ = run(["--help"])
    check(rc == 0 and "--max-steps" in out and "REPL" in out, "--help", out)
    check(run(["-e", "1+2"]) == (0, "3\n", ""), "-e basic")
    check(run(["-e", "print(2*3)"]) == (0, "6\n", ""), "-e print native")

    (WORK / "args.bs").write_text('let a = args()\nprint(a)\nprint(a.len())\n')
    rc, out, err = run([WORK / "args.bs", "x", "y", "--flag"])
    check(rc == 0 and out == '["x", "y", "--flag"]\n3\n', "script args", f"{out} {err}")

    # Shebang script executed directly via /usr/bin/env bloodscript using PATH dir in .work/bin.
    bindir = WORK / "bin"
    bindir.mkdir()
    link = bindir / "bloodscript"
    link.symlink_to(BIN)
    sh = WORK / "hello_shebang.bs"
    sh.write_text("#!/usr/bin/env bloodscript\nprint(40 + 2)\n")
    sh.chmod(0o755)
    env = dict(os.environ)
    env["PATH"] = str(bindir) + ":" + env.get("PATH", "")
    r = run([], env=env)
    check(r[0] == 0, "bare CLI on empty stdin REPL exits 0")
    r = subprocess.run([str(sh)], capture_output=True, text=True, env=env, timeout=30)
    check(r.returncode == 0 and r.stdout == "42\n", "shebang executable", f"{r.returncode} {r.stdout} {r.stderr}")

    # Stdin script via '-', with script args after '-'.
    rc, out, err = run(["-", "z1"], 'print(args()[0])\nprint("ok")\n')
    check((rc, out) == (0, "z1\nok\n"), "stdin - script with args", f"{out} {err}")

    # --check compile only.
    (WORK / "good.bs").write_text("print(123)\n")
    check(run(["--check", WORK / "good.bs"]) == (0, "", ""), "--check good silent")
    (WORK / "syntaxerr.bs").write_text("let apple = 1\nappel\n")
    rc, out, err = run(["--check", WORK / "syntaxerr.bs"])
    check(rc == 1 and "undefined variable" in err and "did you mean" in err and "appel" in err, "--check syntax error", err)

    # Runtime error exit code and caret.
    (WORK / "rterr.bs").write_text("let a = 1\n1 / 0\n")
    rc, out, err = run(["definitely_missing_script_xyz.bs"])
    check(rc == 1 and "definitely_missing_script_xyz.bs" in err and len(err) > 10, "missing file message", f"{rc} {out} {err}")

    rc, out, err = run([WORK / "rterr.bs"])
    check(rc == 1 and "division by zero" in err and "^" in err, "runtime error caret", err)

    # exit() never caught.
    rc, out, err = run(["-e", 'try { exit(7) } catch (e) { print("caught") }\nprint("after")'])
    check(rc == 7 and "caught" not in out and "after" not in out, "exit(7) non-catchable", f"{rc} {out} {err}")

    # Modules on real filesystem, relative nested paths.
    (WORK / "sub" / "util.bs").write_text('fn twice(x) { x * 2 }\nlet greet = "hi"\n')
    (WORK / "sub" / "mid.bs").write_text('import "./util.bs" as u\nfn calc() { u.twice(10) + u.greet.len() }\n')
    (WORK / "top.bs").write_text('import "./sub/mid.bs" as m\nprint(m.calc())\n')
    rc, out, err = run([WORK / "top.bs"])
    check((rc, out) == (0, "22\n"), "nested relative modules", f"{out} {err}")

    (WORK / "lib").mkdir(exist_ok=True)
    (WORK / "lib" / "stats.bs").write_text("let v = 40\n")
    (WORK / "noext.bs").write_text('import "lib/stats" as st\nprint(st.v + 2)\n')
    rc, out, err = run([".work/cli-it/noext.bs"])
    check((rc, out) == (0, "42\n"), "import without .bs finds .bs on disk", f"{rc} {out} {err}")
    rc, out, err = run(["-e", 'import "lib/absent_zz" as m\nprint(1)'])
    check(rc == 1 and "lib/absent_zz" in err and "lib/absent_zz.bs" in err and "tried" in err, "missing module lists tried paths", err)

    # Module error includes file, line, col.
    (WORK / "sub" / "boom.bs").write_text('fn go() {\n  1 / 0\n}\n')
    (WORK / "boomtop.bs").write_text('import "./sub/boom.bs" as b\nb.go()\n')
    rc, out, err = run([".work/cli-it/boomtop.bs"])
    rel_boom = ".work/cli-it/sub/boom.bs"
    check(rc == 1 and f"{rel_boom}:2:5" in err and "division by zero" in err and str(ROOT) not in err, "module error relative file:line:col", err)

    rc, out, err = run(["-e", 'import "./missing_xyz.bs" as m\nprint(1)'])
    check(rc == 1 and err.splitlines()[0] == "<main>:1:8: module './missing_xyz.bs' not found", "missing module error concise", err)

    (WORK / "c1.bs").write_text('import "c2.bs" as b\nprint(1)\n')
    (WORK / "c2.bs").write_text('import "c1.bs" as a\nprint(2)\n')
    (WORK / "cyc_a.bs").write_text('import "cyc_b" as b\nlet x = 1\n')
    (WORK / "cyc_b.bs").write_text('import "cyc_a" as a\nlet y = 2\n')
    (WORK / "cyc_entry.bs").write_text('import "./cyc_a" as a\nprint(a.x)\n')
    rc, out, err = run([".work/cli-it/cyc_entry.bs"])
    expected_chain = ".work/cli-it/cyc_a.bs -> .work/cli-it/cyc_b.bs -> .work/cli-it/cyc_a.bs"
    check(rc == 1 and expected_chain in err and str(ROOT) not in err, "module cycle full clean chain", err)

    # Files, processes, env natives on real OS.
    fsrc = '''
make_dir(".work/cli-it/fdir")
write_file(".work/cli-it/fdir/f.txt", "a")
append_file(".work/cli-it/fdir/f.txt", "b")
print(read_file(".work/cli-it/fdir/f.txt"))
print(list_dir(".work/cli-it/fdir").len())
remove_file(".work/cli-it/fdir/f.txt")
print(exists(".work/cli-it/fdir/f.txt"))
let e = try { read_file(".work/cli-it/fdir/nope.txt") } catch (er) { "io-caught" }
print(e)
let p = run("printf proc_ok")
print(p.stdout + ":" + p.code.to_string() + ":" + p.ok.to_string())
'''
    (WORK / "fio.bs").write_text(fsrc)
    rc, out, err = run([WORK / "fio.bs"])
    check((rc, out) == (0, "ab\n1\nfalse\nio-caught\nproc_ok:0:true\n"), "fs and process natives", f"{rc} {out} {err}")

    (WORK / "sub" / "syn_inner.bs").write_text('let good = 1\nlet bad = "unterminated\n')
    (WORK / "syn_mid.bs").write_text('import "./sub/syn_inner.bs" as s\nlet m = 1\n')
    (WORK / "syn_root.bs").write_text('#!/usr/bin/env bloodscript\nimport "./syn_mid" as m\nprint(1)\n')
    rc, out, err = run([".work/cli-it/syn_root.bs"])
    check(rc == 1 and ".work/cli-it/sub/syn_inner.bs:2:" in err and str(ROOT) not in err and 'let bad = "unterminated' in err, "nested syntax error clean relative path", err)

    # Variadic print, input prompt, run argv without shell.
    rc, out, err = run(["-e", 'print("a", 1, [2])\nprint()'])
    check((rc, out) == (0, "a 1 [2]\n\n"), "variadic print", f"{rc} {out} {err}")
    rc, out, err = run(["-e", 'let x = input("Your name: ")\nprint(x)'], inp="Ada\n")
    check((rc, out) == (0, "Your name: Ada\n"), "input prompt", f"{rc} {out} {err}")
    rc, out, err = run(["-e", 'print(run("echo", ["hi"]).stdout)'])
    check((rc, out) == (0, "hi\n\n"), "run argv basic", f"{rc} {out} {err}")
    rc, out, err = run(["-e", 'let r = run("echo", ["$$HOME", "$(printf BAD)", "a;b"])\nprint(r.stdout)'])
    check((rc, out) == (0, "$HOME $(printf BAD) a;b\n\n"), "run 2-arg never uses shell", f"{rc} {out} {err}")

    # CLI default has no tiny step cap: loop over 2,000,000 iterations completes without --max-steps.
    rc, out, err = run(["-e", "let t = 0\nfor i in 0..2000000 { t += i }\nt"], )
    check(rc == 0 and out.strip() == str(1999999000000), "CLI unlimited default steps", f"{rc} {out} {err}")

    # REPL piped: commands, multi-line, persistent variables, survive error, :quit stops early.
    repl_in = ":help\nlet x = 5\nlet f = { a =>\n    a * 2\n}\nf(x + 1)\n:vars\n1/0\nx + 100\n:quit\nprint(\"NOPE\")\n"
    rc, out, err = run([], repl_in)
    check(rc == 0, "REPL exit 0", err)
    check("12\n" in out and "x = 5\n" in out and "105\n" in out and "NOPE" not in out, "REPL stdout", out)
    check("division by zero" in err and "^" in err, "REPL survived error on stderr", err)

    # REPL block comments: waits for closing */, ignores brackets/quotes inside, nested and unterminated EOF.
    bc_repl = "/* start\n{ ( [ \" still comment /* nested */\n*/ let x = 40\nx + /* c1\nc2 */ 2\n"
    rc, out, err = run([], bc_repl)
    check(rc == 0 and "42\n" in out and "unterminated" not in err, "REPL block comment wait", (rc, out, err))
    rc, out, err = run([], "let s = \"/* text */\"\ns\n")
    check(rc == 0 and "/* text */" in out, "REPL /* in string", (rc, out, err))
    rc, out, err = run([], "/* never closed\n")
    check(rc == 0 and "unterminated block comment" in err, "REPL unterminated block comment at EOF", (rc, out, err))

    # REPL top-level fn and top-level let share live variables across chunks (multi-line fn too).
    lt_repl = "let shared = 0\nfn inc_shared() { shared += 1 }\ninc_shared()\ninc_shared()\nfn inc2() {\n shared += 2\n}\ninc2()\nshared\n:vars\n"
    rc, out, err = run([], lt_repl)
    check(rc == 0 and out == "4\nshared = 4\n" and err == "", "REPL live top fn sharing", (rc, out, err))

    # Round-10 2a: error inside top-level fn of script file keeps file on header and all trace lines.
    trace_rel = ".work/cli-it/trace.bs"
    with open(os.path.join(ROOT, trace_rel), "w") as tf:
        tf.write("let ok = 1\nfn f(x) {\n    1 / 0\n}\nf(2)\n")
    rc, out, err = run([trace_rel])
    check(rc == 1, "trace.bs exit 1", (rc, err))
    check(f"{trace_rel}:3:7: division by zero" in err, "trace header has path:line:col", err)
    check(f"at f ({trace_rel}:3:7)" in err and "at f (line" not in err, "trace f frame has path", err)

    # Round-10 2b: piped REPL error inside fn from earlier line shows defining line source and caret.
    rc, out, err = run([], "let n = 0\nfn g() { n = 50; 1 / 0 }\ng()\n")
    check(rc == 0, "REPL fn error exit 0", (rc, err))
    check("fn g() { n = 50; 1 / 0 }" in err and "| g()" not in err, "REPL shows defining chunk source line", err)

    # Round-10 2c: module init error stack trace names <module ...> and no __bs_ anywhere.
    mod_init_rel = ".work/cli-it/m_bad_init.bs"
    with open(os.path.join(ROOT, mod_init_rel), "w") as mf:
        mf.write("let bad = 1 / 0\n")
    mod_main_rel = ".work/cli-it/m_main_err.bs"
    with open(os.path.join(ROOT, mod_main_rel), "w") as mf:
        mf.write('import "m_bad_init" as m\nprint(m.bad)\n')
    rc, out, err = run([mod_main_rel])
    check(rc == 1 and "<module " in err and "__bs_" not in err, "module trace clean label and no __bs_", err)

    # REPL exit code from exit() and blank EOF piped input.
    check(run([], "exit(9)\n")[0] == 9, "REPL exit(9)")

    shutil.rmtree(WORK)
    print("CLI integration: ok")


if __name__ == "__main__":
    main()
