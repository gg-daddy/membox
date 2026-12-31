#!/usr/bin/env python3
"""Render Homebrew formula and Arch Linux membox-bin packaging files.

Validates a strict semantic version, GitHub repository slug, and release
SHA256SUMS.txt file, then writes deterministic ASCII LF outputs:
  - <out-dir>/Formula/membox.rb
  - <out-dir>/arch/PKGBUILD
  - <out-dir>/arch/.SRCINFO

Python 3 standard library only; strictly ASCII source.
"""

from __future__ import annotations

import argparse
import pathlib
import re
import sys

DEFAULT_REPO = "gg-daddy/membox"
DESCRIPTION = "Local shared memory CLI and stdio MCP server for coding agents"
REQUIRED_TARGETS = ("macos-arm64", "linux-x86_64", "linux-arm64")

VERSION_RE = re.compile(
    r"(?:0|[1-9][0-9]*)\.(?:0|[1-9][0-9]*)\.(?:0|[1-9][0-9]*)"
    r"(?:-[0-9A-Za-z]+(?:\.[0-9A-Za-z]+)*)?"
)
REPO_RE = re.compile(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+")
CHECKSUM_LINE_RE = re.compile(r"([0-9a-f]{64})  ([^\s/]+)")


class ValidationError(Exception):
    """Raised when CLI input or SHA256SUMS.txt fails validation."""


def validate_version(raw: str) -> str:
    version = raw.removeprefix("v")
    if not VERSION_RE.fullmatch(version):
        raise ValidationError(f"invalid version {raw!r}: expected strict semver")
    if "-" in version:
        raise ValidationError(
            f"invalid version {raw!r}: Arch PKGBUILD pkgver does not allow hyphens"
        )
    return version


def validate_repo(repo: str) -> str:
    if not REPO_RE.fullmatch(repo):
        raise ValidationError(f"invalid repo {repo!r}: expected owner/name")
    owner, name = repo.split("/")
    if owner in {".", ".."} or name in {".", ".."}:
        raise ValidationError(f"invalid repo {repo!r}: dot segments are not allowed")
    return repo


def parse_checksums(path: pathlib.Path, version: str) -> dict[str, str]:
    try:
        raw = path.read_bytes()
    except OSError as exc:
        raise ValidationError(f"cannot read checksums file {path}: {exc}") from exc

    try:
        text = raw.decode("ascii")
    except UnicodeDecodeError as exc:
        raise ValidationError(f"checksums file contains non-ASCII data: {exc}") from exc

    seen: dict[str, str] = {}
    for lineno, line in enumerate(text.split("\n"), 1):
        if line == "":
            continue
        match = CHECKSUM_LINE_RE.fullmatch(line)
        if match is None:
            raise ValidationError(
                f"malformed checksum entry at {path}:{lineno}: {line!r}"
            )
        digest, filename = match.groups()
        previous = seen.get(filename)
        if previous is not None and previous != digest:
            raise ValidationError(
                f"conflicting checksum entry for {filename} at {path}:{lineno}"
            )
        seen[filename] = digest

    digests: dict[str, str] = {}
    missing: list[str] = []
    for target in REQUIRED_TARGETS:
        filename = f"membox-{version}-{target}.tar.gz"
        digest = seen.get(filename)
        if digest is None:
            missing.append(filename)
        else:
            digests[target] = digest

    if missing:
        raise ValidationError(
            f"missing required checksum entries: {', '.join(missing)}"
        )
    return digests


def release_url(repo: str, version: str, target: str) -> str:
    return (
        f"https://github.com/{repo}/releases/download/"
        f"v{version}/membox-{version}-{target}.tar.gz"
    )


def render_homebrew_formula(version: str, repo: str, digests: dict[str, str]) -> str:
    macos_arm_url = release_url(repo, version, "macos-arm64")
    linux_x64_url = release_url(repo, version, "linux-x86_64")
    linux_arm_url = release_url(repo, version, "linux-arm64")
    return (
        "class Membox < Formula\n"
        f'  desc "{DESCRIPTION}"\n'
        f'  homepage "https://github.com/{repo}"\n'
        f'  version "{version}"\n'
        '  license "MIT"\n'
        "\n"
        "  on_macos do\n"
        "    on_arm do\n"
        f'      url "{macos_arm_url}"\n'
        f'      sha256 "{digests["macos-arm64"]}"\n'
        "    end\n"
        "  end\n"
        "\n"
        "  on_linux do\n"
        "    on_intel do\n"
        f'      url "{linux_x64_url}"\n'
        f'      sha256 "{digests["linux-x86_64"]}"\n'
        "    end\n"
        "\n"
        "    on_arm do\n"
        f'      url "{linux_arm_url}"\n'
        f'      sha256 "{digests["linux-arm64"]}"\n'
        "    end\n"
        "  end\n"
        "\n"
        "  def install\n"
        '    bin.install "membox"\n'
        "  end\n"
        "\n"
        "  test do\n"
        '    assert_equal "membox #{version}", shell_output("#{bin}/membox --version").strip\n'
        '    ENV["MEMBOX_DB"] = "#{testpath}/membox.db"\n'
        '    system bin/"membox", "remember", "homebrew smoke test", "--topic", "smoke"\n'
        '    assert_match "homebrew smoke test", shell_output("#{bin}/membox")\n'
        "  end\n"
        "end\n"
    )


def render_pkgbuild(version: str, repo: str, digests: dict[str, str]) -> str:
    linux_x64_url = release_url(repo, "${pkgver}", "linux-x86_64")
    linux_arm_url = release_url(repo, "${pkgver}", "linux-arm64")
    return (
        "pkgname=membox-bin\n"
        f"pkgver={version}\n"
        "pkgrel=1\n"
        f'pkgdesc="{DESCRIPTION}"\n'
        "arch=('x86_64' 'aarch64')\n"
        f'url="https://github.com/{repo}"\n'
        "license=('MIT')\n"
        "depends=('glibc')\n"
        "provides=('membox')\n"
        "conflicts=('membox')\n"
        f'source_x86_64=("{linux_x64_url}")\n'
        f'source_aarch64=("{linux_arm_url}")\n'
        f"sha256sums_x86_64=('{digests['linux-x86_64']}')\n"
        f"sha256sums_aarch64=('{digests['linux-arm64']}')\n"
        "\n"
        "package() {\n"
        '  local target=""\n'
        '  case "${CARCH}" in\n'
        '    x86_64) target="linux-x86_64" ;;\n'
        '    aarch64) target="linux-arm64" ;;\n'
        "    *)\n"
        "      printf 'Unsupported architecture: %s\\n' \"${CARCH}\" >&2\n"
        "      return 1\n"
        "      ;;\n"
        "  esac\n"
        '  local srcdir_pkg="${srcdir}/membox-${pkgver}-${target}"\n'
        '  install -Dm755 "${srcdir_pkg}/membox" "${pkgdir}/usr/bin/membox"\n'
        '  install -Dm644 "${srcdir_pkg}/LICENSE" '
        '"${pkgdir}/usr/share/licenses/${pkgname}/LICENSE"\n'
        '  install -Dm644 "${srcdir_pkg}/README.md" '
        '"${pkgdir}/usr/share/doc/${pkgname}/README.md"\n'
        '  install -Dm644 "${srcdir_pkg}/README.zh-CN.md" '
        '"${pkgdir}/usr/share/doc/${pkgname}/README.zh-CN.md"\n'
        "}\n"
    )


def render_srcinfo(version: str, repo: str, digests: dict[str, str]) -> str:
    linux_x64_url = release_url(repo, version, "linux-x86_64")
    linux_arm_url = release_url(repo, version, "linux-arm64")
    return (
        "pkgbase = membox-bin\n"
        f"\tpkgdesc = {DESCRIPTION}\n"
        f"\tpkgver = {version}\n"
        "\tpkgrel = 1\n"
        f"\turl = https://github.com/{repo}\n"
        "\tarch = x86_64\n"
        "\tarch = aarch64\n"
        "\tlicense = MIT\n"
        "\tdepends = glibc\n"
        "\tprovides = membox\n"
        "\tconflicts = membox\n"
        f"\tsource_x86_64 = {linux_x64_url}\n"
        f"\tsha256sums_x86_64 = {digests['linux-x86_64']}\n"
        f"\tsource_aarch64 = {linux_arm_url}\n"
        f"\tsha256sums_aarch64 = {digests['linux-arm64']}\n"
        "\n"
        "pkgname = membox-bin\n"
    )


def write_ascii_file(path: pathlib.Path, content: str) -> None:
    if "\r" in content:
        raise ValidationError(f"internal error: CR found in rendered {path.name}")
    data = content.encode("ascii")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Render Homebrew formula and Arch Linux membox-bin packages."
    )
    parser.add_argument(
        "--version",
        required=True,
        help="Semantic version (optional leading 'v' is stripped).",
    )
    parser.add_argument(
        "--checksums",
        required=True,
        type=pathlib.Path,
        help="Path to release SHA256SUMS.txt.",
    )
    parser.add_argument(
        "--out-dir",
        required=True,
        type=pathlib.Path,
        help="Output directory for Formula/membox.rb, arch/PKGBUILD, and arch/.SRCINFO.",
    )
    parser.add_argument(
        "--repo",
        default=DEFAULT_REPO,
        help=f"GitHub repository slug (default: {DEFAULT_REPO}).",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    try:
        version = validate_version(args.version)
        repo = validate_repo(args.repo)
        digests = parse_checksums(args.checksums, version)
        outputs = {
            args.out_dir / "Formula" / "membox.rb": render_homebrew_formula(
                version, repo, digests
            ),
            args.out_dir / "arch" / "PKGBUILD": render_pkgbuild(version, repo, digests),
            args.out_dir / "arch" / ".SRCINFO": render_srcinfo(version, repo, digests),
        }
        for path, content in outputs.items():
            write_ascii_file(path, content)
    except ValidationError as exc:
        print(f"render_packages.py: {exc}", file=sys.stderr)
        return 1
    except OSError as exc:
        print(f"render_packages.py: write failed: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
