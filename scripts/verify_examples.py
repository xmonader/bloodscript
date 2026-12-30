#!/usr/bin/env python3
"""Run every examples/scripts/*.bs and assert exit code 0 and byte-exact expected stdout."""
import pathlib
import subprocess
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
EX = ROOT / "examples" / "scripts"
EXP = EX / "expected"


def main():
    bin_path = pathlib.Path(sys.argv[1]).resolve() if len(sys.argv) > 1 else ROOT / ".work" / "bs"
    examples = sorted(EX.glob("*.bs"))
    if len(examples) < 25:
        print(f"verify_examples: expected at least 25 examples, found {len(examples)}", file=sys.stderr)
        sys.exit(1)
    failures = []
    for script in examples:
        out_file = EXP / f"{script.stem}.out"
        in_file = EX / "input" / f"{script.stem}.in"
        if not out_file.exists():
            failures.append(f"{script.name}: missing expected output {out_file.name}")
            continue
        expected = out_file.read_text()
        stdin_text = in_file.read_text() if in_file.exists() else ""
        proc = subprocess.run([str(bin_path), str(script)], input=stdin_text, capture_output=True, text=True, cwd=str(ROOT), timeout=60)
        if proc.returncode != 0 or proc.stdout != expected:
            failures.append(f"{script.name}: rc={proc.returncode}\n--- expected ({len(expected)} bytes) ---\n{expected!r}\n--- got ({len(proc.stdout)} bytes) ---\n{proc.stdout!r}\n--- stderr ---\n{proc.stderr}")
    if failures:
        print(f"verify_examples: {len(failures)}/{len(examples)} failed\n", file=sys.stderr)
        for f in failures:
            print(f, file=sys.stderr)
        sys.exit(1)
    print(f"verify_examples: all {len(examples)} examples matched expected output and exited 0")


if __name__ == "__main__":
    main()
