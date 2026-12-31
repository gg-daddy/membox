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
for pattern in (
    "src/*.blood",
    "tests/*.blood",
    "scripts/*.py",
    "scripts/*.sh",
    ".github/workflows/*.yml",
    ".github/actions/*/*.yml",
):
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

pkg_path = pathlib.Path("package.blood")
if not pkg_path.exists():
    errors.append("missing package.blood")
else:
    pkg_no_comments = strip_blood_comments_and_strings(
        pkg_path.read_text(encoding="utf-8", errors="replace"), strip_strings=False
    )
    pkg_versions = re.findall(r'\bversion\s*:\s*"([^"]+)"', pkg_no_comments)
    if len(pkg_versions) != 1:
        errors.append(f"expected single version in package.blood, got {pkg_versions!r}")
    else:
        pkg_version = pkg_versions[0]
        const_def_re = re.compile(r"\bconst\s+MEMBOX_VERSION\b")
        exact_def_re = re.compile(
            r'^\s*priv\s+const\s+MEMBOX_VERSION\s*:\s*str\s*=\s*"([^"]+)"\s*$',
            re.MULTILINE,
        )
        cmd_path = pathlib.Path("src/command.blood")
        if not cmd_path.exists():
            errors.append("missing src/command.blood")
        else:
            cmd_raw = cmd_path.read_text(encoding="utf-8", errors="replace")
            cmd_no_comments = strip_blood_comments_and_strings(cmd_raw, strip_strings=False)
            cmd_versions = exact_def_re.findall(cmd_no_comments)
            if cmd_versions != [pkg_version]:
                errors.append(
                    f"src/command.blood must define priv const MEMBOX_VERSION: str = \"{pkg_version}\" once, got {cmd_versions!r}"
                )
        for p in sorted(pathlib.Path("src").glob("*.blood")):
            code = strip_blood_comments_and_strings(
                p.read_text(encoding="utf-8", errors="replace"), strip_strings=True
            )
            hits = len(const_def_re.findall(code))
            if p == cmd_path:
                if hits != 1:
                    errors.append(f"src/command.blood expected 1 MEMBOX_VERSION definition, found {hits}")
            elif hits > 0:
                errors.append(f"duplicate MEMBOX_VERSION definition in {p}")
        mcp_path = pathlib.Path("src/mcp_server.blood")
        if not mcp_path.exists():
            errors.append("missing src/mcp_server.blood")
        else:
            mcp_no_comments = strip_blood_comments_and_strings(
                mcp_path.read_text(encoding="utf-8", errors="replace"), strip_strings=False
            )
            cfg_calls: list[str] = []
            for m in re.finditer(
                r'\bmcp\.Session\.Config\.new\s*\(\s*"membox"\s*,\s*',
                mcp_no_comments,
            ):
                pos = m.end()
                depth = 1
                while pos < len(mcp_no_comments) and depth > 0:
                    ch = mcp_no_comments[pos]
                    if ch == "(":
                        depth += 1
                    elif ch == ")":
                        depth -= 1
                    pos += 1
                if depth == 0:
                    cfg_calls.append(mcp_no_comments[m.end() : pos - 1].strip())
                else:
                    errors.append(
                        'src/mcp_server.blood has unclosed mcp.Session.Config.new("membox", ...)'
                    )
            if not cfg_calls:
                errors.append(
                    'src/mcp_server.blood missing mcp.Session.Config.new("membox", MEMBOX_VERSION)'
                )
            for arg in cfg_calls:
                if not re.fullmatch(r"MEMBOX_VERSION(?:\.clone\(\))?", arg):
                    errors.append(
                        f'src/mcp_server.blood must pass MEMBOX_VERSION to mcp.Session.Config.new("membox", ...), got {arg!r}'
                    )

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

gh_yaml_files = sorted(pathlib.Path(".").glob(".github/workflows/*.yml")) + sorted(
    pathlib.Path(".").glob(".github/actions/*/*.yml")
)
if gh_yaml_files:
    secret_expr_re = re.compile(r"\$\{\{\s*secrets\.")
    event_expr_re = re.compile(r"\$\{\{\s*github\.event\.")
    run_header_re = re.compile(r"""^(\s*(?:-\s+)?)(?:run|"run"|'run')\s*:\s*(.*)$""")
    block_scalar_re = re.compile(r"^[|>](?:[+-][1-9]?|[1-9][+-]?)?(?:\s+#.*)?$")

    def scan_run_blocks_fallback(path: pathlib.Path, text: str) -> None:
        in_run_block = False
        base_indent = 0
        for lineno, line in enumerate(text.splitlines(), 1):
            stripped = line.lstrip(" ")
            indent = len(line) - len(stripped)
            if in_run_block:
                if stripped == "":
                    continue
                if indent > base_indent:
                    if secret_expr_re.search(line):
                        errors.append(
                            f"unsafe secrets interpolation inside run block in {path}:{lineno}"
                        )
                    if event_expr_re.search(line):
                        errors.append(
                            f"unsafe github.event interpolation inside run block in {path}:{lineno}"
                        )
                    continue
                in_run_block = False
            if stripped == "" or stripped.startswith("#"):
                continue
            m = run_header_re.match(line)
            if m is None:
                continue
            base_indent = len(m.group(1))
            rhs = m.group(2).strip()
            in_run_block = True
            if rhs == "" or rhs.startswith("#") or block_scalar_re.fullmatch(rhs):
                continue
            if secret_expr_re.search(rhs):
                errors.append(
                    f"unsafe secrets interpolation inside run block in {path}:{lineno}"
                )
            if event_expr_re.search(rhs):
                errors.append(
                    f"unsafe github.event interpolation inside run block in {path}:{lineno}"
                )

    try:
        import yaml  # type: ignore[import-untyped]
    except ImportError:
        print(
            "note: PyYAML not installed; skipping structural GitHub Actions YAML validation "
            "(running fallback run-block secret/event scan)",
            file=sys.stderr,
        )
        for yf in gh_yaml_files:
            scan_run_blocks_fallback(yf, yf.read_text(encoding="utf-8"))
    else:
        def scan_run_blocks(node: object, path: pathlib.Path, loc: str) -> None:
            if isinstance(node, dict):
                for key, value in node.items():
                    key_str = str(key)
                    child_loc = f"{loc}.{key_str}" if loc else key_str
                    if key_str == "run" and isinstance(value, str):
                        if secret_expr_re.search(value):
                            errors.append(
                                f"unsafe secrets interpolation inside run block in {path}:{child_loc}"
                            )
                        if event_expr_re.search(value):
                            errors.append(
                                f"unsafe github.event interpolation inside run block in {path}:{child_loc}"
                            )
                    else:
                        scan_run_blocks(value, path, child_loc)
            elif isinstance(node, list):
                for idx, item in enumerate(node):
                    scan_run_blocks(item, path, f"{loc}[{idx}]")

        for yf in gh_yaml_files:
            try:
                doc = yaml.safe_load(yf.read_text(encoding="utf-8"))
            except yaml.YAMLError as exc:
                errors.append(f"invalid YAML in {yf}: {exc}")
                continue
            if not isinstance(doc, dict) or not doc:
                errors.append(f"expected non-empty YAML mapping in {yf}")
                continue
            if yf.parts[:2] == (".github", "workflows"):
                if not isinstance(doc.get("name"), str) or not doc["name"].strip():
                    errors.append(f"workflow {yf} missing non-empty 'name'")
                if "on" not in doc and True not in doc:
                    errors.append(f"workflow {yf} missing 'on' trigger")
                jobs = doc.get("jobs")
                if not isinstance(jobs, dict) or not jobs:
                    errors.append(f"workflow {yf} missing non-empty 'jobs' mapping")
            elif yf.parts[:2] == (".github", "actions"):
                if not isinstance(doc.get("name"), str) or not doc["name"].strip():
                    errors.append(f"action {yf} missing non-empty 'name'")
                if not isinstance(doc.get("description"), str) or not doc["description"].strip():
                    errors.append(f"action {yf} missing non-empty 'description'")
                runs = doc.get("runs")
                if not isinstance(runs, dict) or not isinstance(runs.get("using"), str) or not runs["using"].strip():
                    errors.append(f"action {yf} missing 'runs.using'")
            scan_run_blocks(doc, yf, "")

if errors:
    for err in errors:
        print(f"check failed: {err}", file=sys.stderr)
    sys.exit(1)

print("ok: static checks (ASCII, FFI, holdout, Blood idioms, version parity, workflows)")
PY

if [ "$mode" = "--staged" ] && command -v gitleaks >/dev/null 2>&1; then
  gitleaks protect --staged --redact
fi

if command -v shellcheck >/dev/null 2>&1; then
  shellcheck scripts/check.sh .githooks/pre-commit scripts/install.sh
fi

if command -v ruff >/dev/null 2>&1; then
  ruff check scripts/verify_e2e.py scripts/bench_10k.py scripts/render_packages.py scripts/test_install.py scripts/test_render_packages.py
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
  python3 scripts/test_install.py
  python3 scripts/test_render_packages.py
  blood test --release --timeout 300
  tmp_dir="$(mktemp -d)"
  trap 'rm -rf "$tmp_dir"' EXIT
  blood build -o "$tmp_dir/membox"
  python3 scripts/verify_e2e.py --bin "$tmp_dir/membox"
  python3 scripts/bench_10k.py --bin "$tmp_dir/membox"
fi
