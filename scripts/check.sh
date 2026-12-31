#!/usr/bin/env bash
set -euo pipefail

mode="${1:---fast}"
case "$mode" in
  --fast|--staged|--verify) ;;
  *)
    echo "Usage: scripts/check.sh [--fast|--staged|--verify]" >&2
    exit 2
    ;;
esac

repo_root="$(git rev-parse --show-toplevel)"
cd "$repo_root"

python3 - "$mode" <<'PY'
import os
import pathlib
import re
import subprocess
import sys

mode = sys.argv[1]
errors: list[str] = []

ascii_files: list[pathlib.Path] = []
for pattern in ("src/*.blood", "tests/*.blood", "scripts/*.py", "scripts/*.sh"):
    ascii_files.extend(sorted(pathlib.Path(".").glob(pattern)))
for fixed in ("package.blood", "justfile", ".githooks/pre-commit", "CODING_STANDARDS.md"):
    p = pathlib.Path(fixed)
    if p.exists():
        ascii_files.append(p)

for p in ascii_files:
    data = p.read_bytes()
    for idx, b in enumerate(data):
        if b > 127:
            line_no = data.count(b"\n", 0, idx) + 1
            errors.append(f"non-ASCII byte 0x{b:02x} in {p}:{line_no}")
            break


def strip_blood_comments_and_strings(text: str, strip_strings: bool) -> str:
    """Strips // line comments and optionally blanks normal/raw/triple string bodies."""
    out: list[str] = []
    i = 0
    n = len(text)
    in_str = False
    triple = False
    raw_hashes = -1
    while i < n:
        ch = text[i]
        if in_str:
            if raw_hashes >= 0:
                end_tok = '"' + ("#" * raw_hashes)
                if text.startswith(end_tok, i):
                    out.append(end_tok)
                    i += len(end_tok)
                    in_str = False
                    raw_hashes = -1
                    continue
                if ch == "\n":
                    out.append("\n")
                elif not strip_strings:
                    out.append(ch)
                i += 1
                continue
            if triple:
                if text.startswith('"""', i):
                    out.append('"""')
                    i += 3
                    in_str = False
                    triple = False
                    continue
                if ch == "\n":
                    out.append("\n")
                elif not strip_strings:
                    out.append(ch)
                i += 1
                continue
            if ch == "\\" and i + 1 < n:
                if not strip_strings:
                    out.append(text[i : i + 2])
                i += 2
                continue
            if ch == '"':
                out.append('"')
                i += 1
                in_str = False
                continue
            if ch == "\n":
                out.append("\n")
            elif not strip_strings:
                out.append(ch)
            i += 1
            continue

        if text.startswith("//", i):
            nl = text.find("\n", i)
            if nl == -1:
                break
            out.append("\n")
            i = nl + 1
            continue
        if ch == "r" and (i == 0 or not (text[i - 1].isalnum() or text[i - 1] == "_")):
            j = i + 1
            while j < n and text[j] == "#":
                j += 1
            if j < n and text[j] == '"':
                start_tok = text[i : j + 1]
                out.append(start_tok)
                raw_hashes = j - (i + 1)
                i = j + 1
                in_str = True
                triple = False
                continue
        if text.startswith('"""', i):
            out.append('"""')
            i += 3
            in_str = True
            triple = True
            continue
        if ch == '"':
            out.append('"')
            i += 1
            in_str = True
            triple = False
            continue
        out.append(ch)
        i += 1
    return "".join(out)


ffi_re = re.compile(r"\.Ffi|bsqlite\.cabi|mcp\.http|mcp\.oauth|std\.os\.Libc|std\.sys\.FsSys")
pipe_closure_re = re.compile(r"\|[^|\n]+\|\s*->\s*[^;\n{]*\{")
from_block_re = re.compile(r"\bfrom\s*\{")
redundant_new_re = re.compile(r"\b(?:Map|Vec)\.new<")
typed_for_re = re.compile(r"\bfor\s+[A-Za-z_][A-Za-z0-9_]*\s*:")

ffi_files = [pathlib.Path("package.blood")]
ffi_files.extend(sorted(pathlib.Path("src").glob("*.blood")))
ffi_files.extend(sorted(pathlib.Path("tests").glob("*.blood")))

for p in ffi_files:
    if not p.exists():
        continue
    raw = p.read_text(encoding="utf-8", errors="replace")
    no_comments = strip_blood_comments_and_strings(raw, strip_strings=False)
    for lineno, line in enumerate(no_comments.splitlines(), 1):
        if m := ffi_re.search(line):
            errors.append(f"banned FFI/package token '{m.group(0)}' in {p}:{lineno}")

idiom_files = sorted(pathlib.Path("src").glob("*.blood")) + sorted(pathlib.Path("tests").glob("*.blood"))
for p in idiom_files:
    raw = p.read_text(encoding="utf-8", errors="replace")
    code = strip_blood_comments_and_strings(raw, strip_strings=True)
    for lineno, line in enumerate(code.splitlines(), 1):
        if pipe_closure_re.search(line) and not from_block_re.search(line):
            errors.append(f"legacy pipe closure in {p}:{lineno}: {line.strip()}")
        if redundant_new_re.search(line):
            errors.append(f"redundant generic args on Map.new/Vec.new in {p}:{lineno}: {line.strip()}")
        if typed_for_re.search(line):
            errors.append(f"typed for-loop binder in {p}:{lineno}: {line.strip()}")

if os.environ.get("ALLOW_HOLDOUT_COMMIT") != "1":
    git_cmd = (
        ["git", "diff", "--cached", "--name-only", "--", "tests/holdout"]
        if mode == "--staged"
        else ["git", "status", "--porcelain", "--", "tests/holdout"]
    )
    cp = subprocess.run(git_cmd, capture_output=True, text=True, check=False)
    if cp.returncode != 0:
        errors.append(f"git holdout check failed: {cp.stderr.strip()}")
    elif cp.stdout.strip():
        errors.append(f"tests/holdout/ modified (set ALLOW_HOLDOUT_COMMIT=1 to override):\n{cp.stdout.strip()}")

if errors:
    for err in errors:
        print(f"check failed: {err}", file=sys.stderr)
    sys.exit(1)

print("ok: static checks (ASCII, FFI, holdout, Blood idioms)")
PY

if [ "$mode" = "--staged" ] && command -v gitleaks >/dev/null 2>&1; then
  gitleaks protect --staged --redact
fi

if command -v shellcheck >/dev/null 2>&1; then
  shellcheck scripts/check.sh .githooks/pre-commit
fi

if command -v ruff >/dev/null 2>&1; then
  ruff check scripts/verify_e2e.py scripts/bench_10k.py
fi

blood check

lint_out="$(blood lint 2>&1)"
printf '%s\n' "$lint_out"
if ! grep -qF "ok: 0 lint findings" <<<"$lint_out"; then
  echo "check failed: blood lint did not report 'ok: 0 lint findings'" >&2
  exit 1
fi
if grep -qE '(^|:[0-9]+:[0-9]+: )?(advice|warning|error)( lint\[|:)' <<<"$lint_out"; then
  echo "check failed: blood lint reported findings" >&2
  exit 1
fi

dead_out="$(blood lint --dead --entry membox.main 2>&1)"
printf '%s\n' "$dead_out"
if ! grep -qF "dead: none" <<<"$dead_out"; then
  echo "check failed: blood lint --dead reported dead definitions" >&2
  exit 1
fi

if [ "$mode" = "--verify" ]; then
  blood test --release --timeout 300
  tmp_dir="$(mktemp -d)"
  trap 'rm -rf "$tmp_dir"' EXIT
  blood build -o "$tmp_dir/membox"
  python3 scripts/verify_e2e.py --bin "$tmp_dir/membox"
  python3 scripts/bench_10k.py --bin "$tmp_dir/membox"
fi
