#!/usr/bin/env python3
"""Validation tests for scripts/render_packages.py.

Covers happy-path deterministic rendering, ASCII compliance, Homebrew Ruby
syntax, Arch PKGBUILD syntax and CARCH guard, exact .SRCINFO parity against
makepkg --printsrcinfo, and negative validation cases. Python 3 standard
library only; strictly ASCII source.
"""

from __future__ import annotations

import pathlib
import shutil
import subprocess
import sys
import tempfile
import unittest

SCRIPT_DIR = pathlib.Path(__file__).resolve().parent
RENDER_SCRIPT = SCRIPT_DIR / "render_packages.py"

VERSION = "0.1.0"
DEFAULT_REPO = "gg-daddy/membox"
CUSTOM_REPO = "example-org/membox_fork.1"

SHA_MACOS_ARM64 = "1111111111111111111111111111111111111111111111111111111111111111"
SHA_LINUX_X86_64 = "2222222222222222222222222222222222222222222222222222222222222222"
SHA_LINUX_ARM64 = "3333333333333333333333333333333333333333333333333333333333333333"

TARGETS = {
    "macos-arm64": SHA_MACOS_ARM64,
    "linux-x86_64": SHA_LINUX_X86_64,
    "linux-arm64": SHA_LINUX_ARM64,
}


def build_checksums_text(
    version: str = VERSION,
    overrides: dict[str, str] | None = None,
    omit: str | None = None,
    extra_lines: list[str] | None = None,
) -> str:
    entries = dict(TARGETS)
    if overrides:
        entries.update(overrides)
    lines: list[str] = []
    for target in sorted(entries):
        if target == omit:
            continue
        lines.append(f"{entries[target]}  membox-{version}-{target}.tar.gz")
    if extra_lines:
        lines.extend(extra_lines)
    return "\n".join(lines) + "\n"


def run_renderer(
    version: str,
    checksums_path: pathlib.Path,
    out_dir: pathlib.Path,
    repo: str | None = None,
) -> subprocess.CompletedProcess[str]:
    cmd = [
        sys.executable,
        str(RENDER_SCRIPT),
        "--version",
        version,
        "--checksums",
        str(checksums_path),
        "--out-dir",
        str(out_dir),
    ]
    if repo is not None:
        cmd.extend(["--repo", repo])
    return subprocess.run(cmd, capture_output=True, text=True, check=False)


def significant_lines(text: str) -> list[str]:
    return [
        line
        for line in text.splitlines()
        if line.strip() and not line.lstrip().startswith("#")
    ]


class RenderPackagesTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory(prefix="membox-render-test-")
        self.tmp_dir = pathlib.Path(self._tmp.name)
        self.checksums = self.tmp_dir / "SHA256SUMS.txt"
        self.checksums.write_text(build_checksums_text(), encoding="ascii")

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def _render_ok(
        self,
        out_name: str = "out",
        version: str = VERSION,
        checksums_text: str | None = None,
        repo: str | None = None,
    ) -> pathlib.Path:
        checksums_path = self.checksums
        if checksums_text is not None:
            checksums_path = self.tmp_dir / f"{out_name}-SHA256SUMS.txt"
            checksums_path.write_bytes(checksums_text.encode("utf-8"))
        out_dir = self.tmp_dir / out_name
        cp = run_renderer(version, checksums_path, out_dir, repo=repo)
        self.assertEqual(
            cp.returncode,
            0,
            f"renderer failed unexpectedly: stdout={cp.stdout!r} stderr={cp.stderr!r}",
        )
        return out_dir

    def test_renders_expected_files_ascii_and_deterministic(self) -> None:
        out_a = self._render_ok("run-a")
        out_b = self._render_ok("run-b")

        rel_paths = [
            pathlib.Path("Formula/membox.rb"),
            pathlib.Path("arch/PKGBUILD"),
            pathlib.Path("arch/.SRCINFO"),
        ]
        for rel in rel_paths:
            path_a = out_a / rel
            path_b = out_b / rel
            self.assertTrue(path_a.is_file(), f"missing {rel}")
            bytes_a = path_a.read_bytes()
            bytes_b = path_b.read_bytes()
            self.assertEqual(bytes_a, bytes_b, f"non-deterministic output for {rel}")
            self.assertNotIn(b"\r", bytes_a, f"unexpected CR in {rel}")
            self.assertTrue(all(b <= 127 for b in bytes_a), f"non-ASCII byte in {rel}")

        formula = (out_a / "Formula/membox.rb").read_text(encoding="ascii")
        self.assertIn("class Membox < Formula", formula)
        self.assertIn(f'homepage "https://github.com/{DEFAULT_REPO}"', formula)
        self.assertIn(f'version "{VERSION}"', formula)
        self.assertIn('license "MIT"', formula)
        self.assertIn("on_macos do", formula)
        self.assertIn("on_linux do", formula)
        self.assertIn("on_arm do", formula)
        self.assertIn("on_intel do", formula)
        self.assertIn('bin.install "membox"', formula)
        self.assertIn("test do", formula)
        self.assertIn(
            'assert_equal "membox #{version}", shell_output("#{bin}/membox --version").strip',
            formula,
        )
        self.assertIn('MEMBOX_DB"] = "#{testpath}/membox.db"', formula)
        self.assertIn("remember", formula)
        self.assertIn('shell_output("#{bin}/membox")', formula)
        for target, sha in TARGETS.items():
            url = (
                f"https://github.com/{DEFAULT_REPO}/releases/download/"
                f"v{VERSION}/membox-{VERSION}-{target}.tar.gz"
            )
            self.assertIn(f'url "{url}"', formula)
            self.assertIn(f'sha256 "{sha}"', formula)

        pkgbuild = (out_a / "arch/PKGBUILD").read_text(encoding="ascii")
        self.assertIn("pkgname=membox-bin", pkgbuild)
        self.assertIn(f"pkgver={VERSION}", pkgbuild)
        self.assertIn("pkgrel=1", pkgbuild)
        self.assertIn("arch=('x86_64' 'aarch64')", pkgbuild)
        self.assertIn(f'url="https://github.com/{DEFAULT_REPO}"', pkgbuild)
        self.assertIn("license=('MIT')", pkgbuild)
        self.assertIn("depends=('glibc')", pkgbuild)
        self.assertIn("provides=('membox')", pkgbuild)
        self.assertIn("conflicts=('membox')", pkgbuild)
        self.assertIn(
            f'source_x86_64=("https://github.com/{DEFAULT_REPO}/releases/download/'
            f'v${{pkgver}}/membox-${{pkgver}}-linux-x86_64.tar.gz")',
            pkgbuild,
        )
        self.assertIn(
            f'source_aarch64=("https://github.com/{DEFAULT_REPO}/releases/download/'
            f'v${{pkgver}}/membox-${{pkgver}}-linux-arm64.tar.gz")',
            pkgbuild,
        )
        self.assertIn(f"sha256sums_x86_64=('{SHA_LINUX_X86_64}')", pkgbuild)
        self.assertIn(f"sha256sums_aarch64=('{SHA_LINUX_ARM64}')", pkgbuild)
        self.assertIn("/usr/bin/membox", pkgbuild)
        self.assertIn("/usr/share/licenses/${pkgname}/LICENSE", pkgbuild)
        self.assertIn("/usr/share/doc/${pkgname}/README.md", pkgbuild)
        self.assertIn("/usr/share/doc/${pkgname}/README.zh-CN.md", pkgbuild)

        srcinfo = (out_a / "arch/.SRCINFO").read_text(encoding="ascii")
        self.assertIn("pkgbase = membox-bin", srcinfo)
        self.assertIn(f"\tpkgver = {VERSION}", srcinfo)
        self.assertIn("\tlicense = MIT", srcinfo)
        self.assertIn(f"\tsha256sums_x86_64 = {SHA_LINUX_X86_64}", srcinfo)
        self.assertIn(f"\tsha256sums_aarch64 = {SHA_LINUX_ARM64}", srcinfo)
        self.assertIn("\npkgname = membox-bin\n", srcinfo)

    def test_strips_optional_leading_v_and_accepts_custom_repo(self) -> None:
        out_dir = self._render_ok("custom", version=f"v{VERSION}", repo=CUSTOM_REPO)
        formula = (out_dir / "Formula/membox.rb").read_text(encoding="ascii")
        self.assertIn(f'version "{VERSION}"', formula)
        self.assertIn(f'homepage "https://github.com/{CUSTOM_REPO}"', formula)
        self.assertIn(
            f"https://github.com/{CUSTOM_REPO}/releases/download/"
            f"v{VERSION}/membox-{VERSION}-macos-arm64.tar.gz",
            formula,
        )
        self.assertNotIn("vv0.1.0", formula)

        pkgbuild = (out_dir / "arch/PKGBUILD").read_text(encoding="ascii")
        self.assertIn(f'url="https://github.com/{CUSTOM_REPO}"', pkgbuild)
        self.assertIn(f"pkgver={VERSION}", pkgbuild)

        srcinfo = (out_dir / "arch/.SRCINFO").read_text(encoding="ascii")
        self.assertIn(f"\turl = https://github.com/{CUSTOM_REPO}", srcinfo)
        self.assertIn(
            f"\tsource_x86_64 = https://github.com/{CUSTOM_REPO}/releases/download/"
            f"v{VERSION}/membox-{VERSION}-linux-x86_64.tar.gz",
            srcinfo,
        )

    def test_accepts_identical_duplicate_and_extra_checksum_entries(self) -> None:
        text = build_checksums_text(
            extra_lines=[
                f"{SHA_MACOS_ARM64}  membox-{VERSION}-macos-arm64.tar.gz",
                f"{'4' * 64}  membox-{VERSION}-notes.txt",
            ]
        )
        out_dir = self._render_ok("extra", checksums_text=text)
        self.assertTrue((out_dir / "Formula/membox.rb").is_file())

    def test_ruby_syntax_valid(self) -> None:
        if shutil.which("ruby") is None:
            self.skipTest("ruby not installed")
        out_dir = self._render_ok("ruby-check")
        cp = subprocess.run(
            ["ruby", "-c", str(out_dir / "Formula/membox.rb")],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(cp.returncode, 0, f"ruby -c failed: {cp.stdout}{cp.stderr}")

    def test_pkgbuild_bash_syntax_valid_and_rejects_bad_carch(self) -> None:
        out_dir = self._render_ok("bash-check")
        pkgbuild = out_dir / "arch/PKGBUILD"
        cp = subprocess.run(
            ["bash", "-n", str(pkgbuild)],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(cp.returncode, 0, f"bash -n failed: {cp.stdout}{cp.stderr}")

        bad_arch = subprocess.run(
            [
                "bash",
                "-c",
                'set -euo pipefail; source "$1"; CARCH=i686; package',
                "_",
                str(pkgbuild),
            ],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(bad_arch.returncode, 1)
        self.assertTrue(bad_arch.stderr.strip(), "expected stderr for bad CARCH")

    def test_srcinfo_matches_makepkg_printsrcinfo(self) -> None:
        if shutil.which("makepkg") is None:
            self.skipTest("makepkg not installed")
        out_dir = self._render_ok("srcinfo-check")
        arch_dir = out_dir / "arch"
        cp = subprocess.run(
            ["makepkg", "--printsrcinfo"],
            cwd=arch_dir,
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(
            cp.returncode,
            0,
            f"makepkg --printsrcinfo failed: {cp.stdout}{cp.stderr}",
        )
        rendered = (arch_dir / ".SRCINFO").read_text(encoding="ascii")
        self.assertEqual(
            significant_lines(rendered),
            significant_lines(cp.stdout),
        )

    def test_rejects_missing_target_archive(self) -> None:
        for missing_target in sorted(TARGETS):
            with self.subTest(missing=missing_target):
                cs_path = self.tmp_dir / f"missing-{missing_target}.txt"
                cs_path.write_text(
                    build_checksums_text(omit=missing_target),
                    encoding="ascii",
                )
                out_dir = self.tmp_dir / f"out-missing-{missing_target}"
                cp = run_renderer(VERSION, cs_path, out_dir)
                self.assertEqual(cp.returncode, 1, f"stderr={cp.stderr!r}")
                self.assertIn("missing required checksum", cp.stderr.lower())
                self.assertIn(missing_target, cp.stderr)
                self.assertFalse(out_dir.exists())

    def test_rejects_malformed_checksums(self) -> None:
        cases = {
            "non-hex": build_checksums_text(overrides={"macos-arm64": "g" * 64}),
            "short-hex": build_checksums_text(overrides={"linux-x86_64": "a" * 63}),
            "long-hex": build_checksums_text(overrides={"linux-arm64": "a" * 65}),
            "uppercase-hex": build_checksums_text(overrides={"macos-arm64": "A" * 64}),
            "single-space": build_checksums_text().replace("  ", " ", 1),
            "garbage-line": build_checksums_text(extra_lines=["not a checksum line"]),
            "crlf": build_checksums_text().replace("\n", "\r\n"),
            "whitespace-line": build_checksums_text(extra_lines=["   "]),
            "non-ascii": build_checksums_text(
                extra_lines=[f"{'5' * 64}  membox-cafe\u00e9.tar.gz"]
            ),
        }
        for name, content in cases.items():
            with self.subTest(case=name):
                cs_path = self.tmp_dir / f"bad-{name}.txt"
                cs_path.write_bytes(content.encode("utf-8"))
                out_dir = self.tmp_dir / f"out-bad-{name}"
                cp = run_renderer(VERSION, cs_path, out_dir)
                self.assertEqual(cp.returncode, 1, f"stderr={cp.stderr!r}")
                self.assertIn("checksum", cp.stderr.lower())
                self.assertFalse(out_dir.exists())

    def test_rejects_duplicate_conflicting_checksum(self) -> None:
        cs_path = self.tmp_dir / "conflict.txt"
        cs_path.write_text(
            build_checksums_text(
                extra_lines=[f"{'9' * 64}  membox-{VERSION}-macos-arm64.tar.gz"]
            ),
            encoding="ascii",
        )
        out_dir = self.tmp_dir / "out-conflict"
        cp = run_renderer(VERSION, cs_path, out_dir)
        self.assertEqual(cp.returncode, 1, f"stderr={cp.stderr!r}")
        self.assertIn("conflicting checksum", cp.stderr.lower())
        self.assertFalse(out_dir.exists())

    def test_rejects_missing_checksums_file(self) -> None:
        out_dir = self.tmp_dir / "out-no-file"
        cp = run_renderer(VERSION, self.tmp_dir / "does-not-exist.txt", out_dir)
        self.assertEqual(cp.returncode, 1, f"stderr={cp.stderr!r}")
        self.assertIn("cannot read checksums", cp.stderr.lower())
        self.assertFalse(out_dir.exists())

    def test_rejects_invalid_versions(self) -> None:
        bad_versions = [
            "",
            "v",
            "vv0.1.0",
            "0.1",
            "0.1.a",
            "abc",
            "0.1.0\n",
            "0.1.0;id",
            '0.1.0" + `id` + "',
            "0.1.0$(id)",
            "0.1.0-rc.1",
            "00.01.00",
            "1.2.3.4",
            "0.1.0.foo.bar",
            "0.1.0/../../x",
            "0.1.0:1",
        ]
        for idx, bad_ver in enumerate(bad_versions):
            with self.subTest(version=bad_ver):
                out_dir = self.tmp_dir / f"out-bad-ver-{idx}"
                cp = run_renderer(bad_ver, self.checksums, out_dir)
                self.assertEqual(cp.returncode, 1, f"stderr={cp.stderr!r}")
                self.assertIn("version", cp.stderr.lower())
                self.assertFalse(out_dir.exists())

    def test_rejects_invalid_repos(self) -> None:
        bad_repos = [
            "",
            "noslash",
            "a/b/c",
            "../repo",
            "owner/..",
            "./repo",
            "owner/.",
            "owner/repo$(id)",
            'owner/repo"x',
            "owner/repo\n",
        ]
        for idx, bad_repo in enumerate(bad_repos):
            with self.subTest(repo=bad_repo):
                out_dir = self.tmp_dir / f"out-bad-repo-{idx}"
                cp = run_renderer(VERSION, self.checksums, out_dir, repo=bad_repo)
                self.assertEqual(cp.returncode, 1, f"stderr={cp.stderr!r}")
                self.assertIn("repo", cp.stderr.lower())
                self.assertFalse(out_dir.exists())


if __name__ == "__main__":
    unittest.main()
