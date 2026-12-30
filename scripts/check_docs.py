#!/usr/bin/env python3
"""Extract every `blood` code block from docs/embedding.md into standalone workspace member files.

Runs `blood check` and `blood test` on those blocks and restores workspace.blood in a finally block.
All scratch output stays under .work/doccheck/ (git-ignored).
"""
import os
import re
import subprocess
import sys
from pathlib import Path

root = Path(__file__).resolve().parent.parent
doc = (root / "docs/embedding.md").read_text()
blocks = re.findall(r"```blood\n(.*?)```", doc, flags=re.S)
if not blocks:
    print("check_docs: no blood blocks found in docs/embedding.md")
    sys.exit(1)

member = root / ".work/doccheck"
src_dir = member / "src"
src_dir.mkdir(parents=True, exist_ok=True)
(member / "package.blood").write_text(
    'Package {\n'
    '    name: "doccheck",\n'
    '    src: "src",\n'
    '    caps: [],\n'
    '    test_caps: [.Stdio],\n'
    '    deps: [Dep { name: "bloodscript", source: .Path { path: "../.." }, caps: [] }],\n'
    '}\n'
)
(member / "workspace.blood").write_text(
    'Workspace { members: ["."], toolchain: "0.0.25" }\n'
)
for old in src_dir.glob("*.blood"):
    old.unlink()
for i, b in enumerate(blocks):
    (src_dir / f"block_{i}.blood").write_text(b)

ws_path = root / "workspace.blood"
orig_ws = ws_path.read_text()
try:
    members = re.search(r'members:\s*\[(.*?)\]', orig_ws, flags=re.S)
    if not members:
        raise RuntimeError("workspace.blood has no members list")
    inner = members.group(1).rstrip()
    sep = "," if inner.strip() and not inner.rstrip().endswith(",") else ""
    updated_inner = f'{inner}{sep} ".work/doccheck"'
    new_ws = orig_ws[:members.start(1)] + updated_inner + orig_ws[members.end(1):]
    ws_path.write_text(new_ws)
    for cmd in (["blood", "check", ".work/doccheck"], ["blood", "test", ".work/doccheck"]):
        proc = subprocess.run(cmd, cwd=str(root), capture_output=True, text=True, timeout=300)
        print("$", " ".join(cmd), "exit", proc.returncode)
        print(proc.stdout + proc.stderr, end="")
        if proc.returncode != 0:
            sys.exit(proc.returncode)
finally:
    ws_path.write_text(orig_ws)
print(f"check_docs: {len(blocks)} code blocks compiled and tested")
