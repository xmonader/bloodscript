#!/usr/bin/env python3
"""Run every code block in project docs.

- `blood` blocks in docs/embedding.md and README.md are extracted into standalone Blood files and run
  through `blood check` and `blood test` as a temporary workspace member (restored in `finally`).
- `sh` blocks (each paired with an `out` block, run via `bash -c` with built CLI on PATH) and `bs` blocks in README.md and docs/*.md are
  written under .work/ and run by the built bloodscript CLI, asserting exit code 0 and exact stdout.
All scratch output stays under .work/doccheck/ (git-ignored).
"""
import os
import re
import subprocess
import sys
from pathlib import Path

root = Path(__file__).resolve().parent.parent
member = root / ".work" / "doccheck"
src_dir = member / "src"
src_dir.mkdir(parents=True, exist_ok=True)

# Build CLI binary first, before touching workspace.blood.
build_bin = member / "bs-doccheck"
proc = subprocess.run(["blood", "build", "bloodscript_cli.main", "-o", str(build_bin)], cwd=str(root), capture_output=True, text=True, timeout=300)
if proc.returncode != 0:
    print(proc.stdout + proc.stderr, end="")
    sys.exit(proc.returncode)

blood_sources = []
for doc_rel in ("docs/embedding.md", "README.md"):
    txt = (root / doc_rel).read_text()
    for b in re.findall(r"```blood\n(.*?)```", txt, flags=re.S):
        blood_sources.append(b)

if blood_sources:
    (member / "package.blood").write_text(
        'Package {\n'
        '    name: "doccheck",\n'
        '    src: "src",\n'
        '    caps: [],\n'
        '    test_caps: [.Stdio],\n'
        '    deps: [Dep { name: "bloodscript", source: .Path { path: "../.." }, caps: [] }],\n'
        '}\n'
    )
    (member / "workspace.blood").write_text('Workspace { members: ["."], toolchain: "0.0.25" }\n')
    for old in src_dir.glob("*.blood"):
        old.unlink()
    for i, b in enumerate(blood_sources):
        (src_dir / f"block_{i}.blood").write_text(b)

    ws_path = root / "workspace.blood"
    orig_ws = ws_path.read_text()
    try:
        m = re.search(r'members:\s*\[(.*?)\]', orig_ws, flags=re.S)
        if not m:
            raise RuntimeError("workspace.blood has no members list")
        inner = m.group(1).rstrip()
        sep = "," if inner.strip() and not inner.rstrip().endswith(",") else ""
        updated_inner = f'{inner}{sep} ".work/doccheck"'
        new_ws = orig_ws[:m.start(1)] + updated_inner + orig_ws[m.end(1):]
        ws_path.write_text(new_ws)
        for cmd in (["blood", "check", ".work/doccheck"], ["blood", "test", ".work/doccheck"]):
            p = subprocess.run(cmd, cwd=str(root), capture_output=True, text=True, timeout=300)
            print("$", " ".join(cmd), "exit", p.returncode)
            print(p.stdout + p.stderr, end="")
            if p.returncode != 0:
                sys.exit(p.returncode)
    finally:
        ws_path.write_text(orig_ws)
    print(f"check_docs: {len(blood_sources)} blood blocks compiled and tested")

# bs blocks + expected out blocks.
md_files = [root / "README.md"] + sorted((root / "docs").glob("*.md"))
bs_dir = member / "bs_scripts"
bs_dir.mkdir(parents=True, exist_ok=True)
for old in bs_dir.glob("*.bs"):
    old.unlink()

bs_count = 0
for md in md_files:
    text = md.read_text()
    n_raw = len(re.findall(r"```bs\n", text))
    pairs = list(re.finditer(r"```bs\n(.*?)```\n+```out\n(.*?)```", text, flags=re.S))
    if len(pairs) != n_raw:
        print(f"check_docs: {md.name} has {n_raw} bs blocks but only {len(pairs)} paired with an out block")
        sys.exit(1)
    for match in pairs:
        script_src = match.group(1)
        expected_out = match.group(2)
        script_path = bs_dir / f"bs_{bs_count:03d}.bs"
        script_path.write_text(script_src)
        r = subprocess.run([str(build_bin), str(script_path)], cwd=str(root), input="", capture_output=True, text=True, timeout=30)
        if r.returncode != 0 or r.stdout != expected_out:
            print(f"check_docs: bs block #{bs_count} in {md.name} FAILED (rc={r.returncode})")
            print("--- script ---")
            print(script_src)
            print(f"--- expected ({len(expected_out)} chars) ---")
            print(repr(expected_out))
            print(f"--- actual stdout ({len(r.stdout)} chars) ---")
            print(repr(r.stdout))
            print("--- stderr ---")
            print(r.stderr)
            sys.exit(1)
        bs_count += 1

sh_count = 0
sh_bin_dir = member / "sh-bin"
sh_bin_dir.mkdir(parents=True, exist_ok=True)
sh_link = sh_bin_dir / "bloodscript"
if sh_link.exists() or sh_link.is_symlink():
    sh_link.unlink()
sh_link.symlink_to(build_bin)
sh_env = dict(os.environ)
sh_env["PATH"] = str(sh_bin_dir) + ":" + sh_env.get("PATH", "")
for md in md_files:
    text = md.read_text()
    n_sh = len(re.findall(r"```sh\n", text))
    sh_pairs = list(re.finditer(r"```sh\n(.*?)```\n+```out\n(.*?)```", text, flags=re.S))
    if len(sh_pairs) != n_sh:
        print(f"check_docs: {md.name} has {n_sh} sh blocks but only {len(sh_pairs)} paired with an out block")
        sys.exit(1)
    for match in sh_pairs:
        shell_src = match.group(1)
        expected_out = match.group(2)
        r = subprocess.run(["bash", "-c", shell_src], cwd=str(root), env=sh_env, input="", capture_output=True, text=True, timeout=60)
        if r.returncode != 0 or r.stdout != expected_out:
            print(f"check_docs: sh block #{sh_count} in {md.name} FAILED (rc={r.returncode})")
            print("--- shell ---")
            print(shell_src)
            print("--- expected ---")
            print(repr(expected_out))
            print("--- actual stdout ---")
            print(repr(r.stdout))
            print("--- stderr ---")
            print(r.stderr)
            sys.exit(1)
        sh_count += 1

print(f"check_docs: {bs_count} bs+out and {sh_count} sh+out blocks executed with exact stdout match; all doc blocks verified")
