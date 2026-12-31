#!/usr/bin/env python3
"""Loopback HTTP mock-release tests for scripts/install.sh."""

from __future__ import annotations

import hashlib
import io
import json
import os
import stat
import subprocess
import tarfile
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
INSTALL_SCRIPT = REPO_ROOT / "scripts" / "install.sh"
TARGETS = ("macos-arm64", "linux-x86_64", "linux-arm64")


def build_release_archive(version: str, target: str) -> bytes:
    """Builds a mock release tarball matching the shared artifact contract."""
    top = f"membox-{version}-{target}"
    buf = io.BytesIO()
    files: list[tuple[str, bytes, int]] = [
        (
            f"{top}/membox",
            (
                "#!/bin/sh\n"
                'if [ "${1:-}" = "--version" ]; then\n'
                f'  echo "membox {version}"\n'
                "  exit 0\n"
                "fi\n"
                'echo "mock membox"\n'
            ).encode("ascii"),
            0o755,
        ),
        (f"{top}/LICENSE", b"MIT License\n", 0o644),
        (f"{top}/README.md", b"# membox\n", 0o644),
        (f"{top}/README.zh-CN.md", b"# membox (zh-CN)\n", 0o644),
    ]
    with tarfile.open(fileobj=buf, mode="w:gz") as tf:
        for name, data, mode in files:
            info = tarfile.TarInfo(name=name)
            info.size = len(data)
            info.mode = mode
            info.uid = 0
            info.gid = 0
            info.uname = ""
            info.gname = ""
            tf.addfile(info, io.BytesIO(data))
    return buf.getvalue()


def format_checksums(entries: list[tuple[str, bytes]]) -> bytes:
    """Formats sorted SHA256SUMS.txt lines with two spaces and LF."""
    lines = [
        f"{hashlib.sha256(data).hexdigest()}  {filename}\n"
        for filename, data in sorted(entries, key=lambda item: item[0])
    ]
    return "".join(lines).encode("ascii")


def make_mock_server(
    routes: dict[str, tuple[int, str, bytes]],
) -> tuple[ThreadingHTTPServer, list[str]]:
    """Starts a loopback ThreadingHTTPServer serving static routes and recording paths."""
    requests: list[str] = []
    lock = threading.Lock()

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            with lock:
                requests.append(self.path)
            entry = routes.get(self.path)
            if entry is None:
                self.send_response(404)
                self.send_header("Content-Type", "text/plain")
                body = b"not found\n"
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
                return
            status, content_type, body = entry
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, format: str, *args: object) -> None:
            del format, args

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    return server, requests


def default_routes(
    version: str = "0.1.0",
) -> tuple[dict[str, tuple[int, str, bytes]], dict[str, bytes]]:
    """Creates default mock release routes and raw archive bytes keyed by target."""
    routes: dict[str, tuple[int, str, bytes]] = {}
    archives: dict[str, bytes] = {}
    checksum_entries: list[tuple[str, bytes]] = []
    for target in TARGETS:
        filename = f"membox-{version}-{target}.tar.gz"
        data = build_release_archive(version, target)
        archives[target] = data
        checksum_entries.append((filename, data))
        routes[f"/download/v{version}/{filename}"] = (200, "application/gzip", data)
    routes[f"/download/v{version}/SHA256SUMS.txt"] = (
        200,
        "text/plain",
        format_checksums(checksum_entries),
    )
    latest_body = json.dumps({"tag_name": f"v{version}"}).encode("ascii")
    routes["/api/latest"] = (200, "application/json", latest_body)
    return routes, archives


def write_stub_binary(install_dir: Path, text: str) -> Path:
    """Writes a pre-existing mock membox binary into install_dir."""
    install_dir.mkdir(parents=True, exist_ok=True)
    bin_path = install_dir / "membox"
    bin_path.write_text(
        f'#!/bin/sh\necho "{text}"\n',
        encoding="ascii",
    )
    bin_path.chmod(0o755)
    return bin_path


class InstallScriptTest(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.install_dir = self.root / "bin"
        routes, self.archives = default_routes("0.1.0")
        self.routes = routes
        self.server, self.requests = make_mock_server(self.routes)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.addCleanup(self.stop_server)
        host, port = self.server.server_address
        self.base_url = f"http://{host}:{port}/download"
        self.api_url = f"http://{host}:{port}/api/latest"

    def stop_server(self) -> None:
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=5)

    def run_installer(
        self,
        *,
        version: str | None = "0.1.0",
        os_name: str = "Linux",
        arch: str = "x86_64",
        install_dir: Path | None = None,
        extra_path: str | None = None,
    ) -> subprocess.CompletedProcess[str]:
        target_dir = install_dir if install_dir is not None else self.install_dir
        path_val = os.environ.get("PATH", "/usr/bin:/bin")
        if extra_path is not None:
            path_val = extra_path
        env = {
            "HOME": str(self.root / "home"),
            "PATH": path_val,
            "MEMBOX_BASE_URL": self.base_url,
            "MEMBOX_API_URL": self.api_url,
            "MEMBOX_INSTALL_DIR": str(target_dir),
            "MEMBOX_OS": os_name,
            "MEMBOX_ARCH": arch,
        }
        if version is not None:
            env["MEMBOX_VERSION"] = version
        return subprocess.run(
            ["/bin/sh", str(INSTALL_SCRIPT)],
            env=env,
            capture_output=True,
            text=True,
            timeout=15,
            check=False,
        )

    def assert_installed(
        self, install_dir: Path, expected_version: str = "0.1.0"
    ) -> None:
        bin_path = install_dir / "membox"
        self.assertTrue(bin_path.is_file(), f"expected binary at {bin_path}")
        self.assertEqual(stat.S_IMODE(bin_path.stat().st_mode), 0o755)
        self.assertEqual(sorted(p.name for p in install_dir.iterdir()), ["membox"])
        ver_proc = subprocess.run(
            [str(bin_path), "--version"],
            capture_output=True,
            text=True,
            timeout=5,
            check=False,
        )
        self.assertEqual(ver_proc.returncode, 0, ver_proc.stderr)
        self.assertEqual(ver_proc.stdout.strip(), f"membox {expected_version}")

    def test_happy_path_without_leading_v_and_path_hint(self) -> None:
        res = self.run_installer(version="0.1.0")
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assert_installed(self.install_dir, "0.1.0")
        self.assertIn("PATH", res.stdout)
        self.assertIn(str(self.install_dir), res.stdout)

    def test_happy_path_with_leading_v_and_no_path_hint_when_in_path(self) -> None:
        base_path = os.environ.get("PATH", "/usr/bin:/bin")
        res = self.run_installer(
            version="v0.1.0",
            extra_path=f"{self.install_dir}:{base_path}",
        )
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assert_installed(self.install_dir, "0.1.0")
        self.assertNotIn("export PATH=", res.stdout)

    def test_trailing_slash_in_path_suppresses_path_hint(self) -> None:
        base_path = os.environ.get("PATH", "/usr/bin:/bin")
        res = self.run_installer(
            version="0.1.0",
            extra_path=f"{self.install_dir}/:{base_path}",
        )
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assert_installed(self.install_dir, "0.1.0")
        self.assertNotIn("export PATH=", res.stdout)

    def test_latest_release_resolution_via_api_url(self) -> None:
        res = self.run_installer(version=None)
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assert_installed(self.install_dir, "0.1.0")
        self.assertIn("/api/latest", self.requests)

    def test_atomic_upgrade_replaces_existing_binary_without_temp_files(self) -> None:
        write_stub_binary(self.install_dir, "membox 0.0.1")
        res = self.run_installer(version="0.1.0")
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assert_installed(self.install_dir, "0.1.0")

    def test_tampered_archive_fails_and_preserves_existing_binary(self) -> None:
        bin_path = write_stub_binary(self.install_dir, "membox 0.0.1")
        original = bin_path.read_bytes()
        archive_path = "/download/v0.1.0/membox-0.1.0-linux-x86_64.tar.gz"
        self.routes[archive_path] = (
            200,
            "application/gzip",
            self.archives["linux-x86_64"] + b"tampered",
        )
        res = self.run_installer(version="0.1.0")
        self.assertNotEqual(res.returncode, 0)
        self.assertIn("checksum", res.stderr.lower())
        self.assertEqual(bin_path.read_bytes(), original)
        self.assertEqual(sorted(p.name for p in self.install_dir.iterdir()), ["membox"])

    def test_missing_checksum_entry_fails(self) -> None:
        write_stub_binary(self.install_dir, "membox 0.0.1")
        only_arm = [
            ("membox-0.1.0-linux-arm64.tar.gz", self.archives["linux-arm64"]),
        ]
        self.routes["/download/v0.1.0/SHA256SUMS.txt"] = (
            200,
            "text/plain",
            format_checksums(only_arm),
        )
        res = self.run_installer(version="0.1.0", os_name="Linux", arch="x86_64")
        self.assertNotEqual(res.returncode, 0)
        self.assertTrue(
            "checksum" in res.stderr.lower() or "sha256sums" in res.stderr.lower(),
            res.stderr,
        )
        self.assertEqual(sorted(p.name for p in self.install_dir.iterdir()), ["membox"])
        check = subprocess.run(
            [str(self.install_dir / "membox")],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(check.stdout.strip(), "membox 0.0.1")

    def test_missing_version_http_404_fails(self) -> None:
        res = self.run_installer(version="9.9.9")
        self.assertNotEqual(res.returncode, 0)
        self.assertNotEqual(res.returncode, 127, res.stderr)
        self.assertTrue(
            any("/download/v9.9.9/" in path for path in self.requests),
            f"expected 404 request for v9.9.9, got {self.requests}",
        )
        self.assertFalse(self.install_dir.exists())

    def test_unsupported_platforms_fail_with_clear_messages(self) -> None:
        intel = self.run_installer(os_name="Darwin", arch="x86_64")
        self.assertNotEqual(intel.returncode, 0)
        intel_err = intel.stderr.lower()
        self.assertIn("intel macos", intel_err)
        self.assertIn("source", intel_err)
        self.assertIn("#4-build-from-source", intel.stderr)

        freebsd = self.run_installer(os_name="FreeBSD", arch="x86_64")
        self.assertNotEqual(freebsd.returncode, 0)
        self.assertIn("unsupported", freebsd.stderr.lower())

    def test_target_mapping_matrix(self) -> None:
        cases = [
            ("Linux", "x86_64", "linux-x86_64"),
            ("Linux", "amd64", "linux-x86_64"),
            ("Linux", "aarch64", "linux-arm64"),
            ("Linux", "arm64", "linux-arm64"),
            ("Darwin", "arm64", "macos-arm64"),
            ("Darwin", "ARM64", "macos-arm64"),
        ]
        for os_name, arch, expected_target in cases:
            with self.subTest(os_name=os_name, arch=arch):
                self.requests.clear()
                sub_dir = self.root / f"bin-{os_name}-{arch}"
                res = self.run_installer(
                    version="0.1.0",
                    os_name=os_name,
                    arch=arch,
                    install_dir=sub_dir,
                )
                self.assertEqual(res.returncode, 0, res.stderr)
                self.assert_installed(sub_dir, "0.1.0")
                expected_path = (
                    f"/download/v0.1.0/membox-0.1.0-{expected_target}.tar.gz"
                )
                self.assertIn(expected_path, self.requests)

    def test_invalid_version_rejected_before_network(self) -> None:
        for bad in ("../bad", "", "v", "0.1.0/evil", "0.1.0;id", "0.1..0", "00.01.00"):
            with self.subTest(version=bad):
                self.requests.clear()
                res = self.run_installer(version=bad)
                self.assertNotEqual(res.returncode, 0)
                self.assertIn("invalid version", res.stderr.lower())
                self.assertEqual(self.requests, [])


if __name__ == "__main__":
    unittest.main(verbosity=2)
