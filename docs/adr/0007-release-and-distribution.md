# ADR-0007: Release matrix, Linux baseline, and distribution pipeline

- Status: Accepted
- Date: 2026-12-31
- Related: Spec #15, `LICENSE`, `CHANGELOG.md`, `README.md`

## Context

`membox` v0.1 ships as a public MIT-licensed single binary written in Blood v0.0.27 with no C FFI. Users run primarily on Apple Silicon macOS and Omarchy/Arch Linux (x86_64 and arm64), plus Ubuntu/Debian servers and older CPUs without AVX2.

Blood v0.0.27 constrains the build environment:

- It publishes prebuilt toolchains only for `macos-arm64`, `linux-x86_64`, and `linux-arm64` (no `macos-x86_64` toolchain; Intel macOS is cross-compile only).
- Compiling generated code requires Clang 16+, newer than Ubuntu 22.04's default Clang 14.
- Its default CPU target on x86_64 is `x86-64-v3` (requiring AVX2), and on Linux arm64 it enables optional dotprod instructions unless overridden.
- Building on rolling-release Arch/Omarchy links against `GLIBC_2.38+`, which fails to start on Ubuntu 22.04 (`glibc 2.35`) or Debian 12 (`glibc 2.36`).

Downstream publishing repositories (Homebrew Tap and AUR) and their CI secrets may not exist when the release pipeline first runs, and Apple Developer ID credentials are not provisioned for v0.1.

## Decision

- **Native 3-target build matrix**: build natively on GitHub-hosted runners for `macos-arm64` (`macos-15`), `linux-x86_64` (`ubuntu-22.04`), and `linux-arm64` (`ubuntu-22.04-arm`). Exclude Intel macOS (`macos-x86_64`) and Windows from prebuilt v0.1 releases because Blood v0.0.27 ships no `macos-x86_64` toolchain and Windows is out of scope.
- **Linux compatibility baseline**: build both Linux targets on `ubuntu-22.04` (glibc 2.35 floor, compatible with Ubuntu 22.04+, Debian 12+, and Arch/Omarchy glibc 2.38+). Install `clang-18` from `apt.llvm.org` using a scoped `signed-by=/etc/apt/keyrings/apt-llvm-org.asc` keyring and set `BLOOD_CC=clang-18` to satisfy Blood's Clang 16+ requirement. Set `BLOOD_CPU=generic` on both Linux targets to avoid `x86-64-v3`/AVX2 requirements on x86_64 and dotprod requirements on arm64. macOS builds keep Blood's default `apple-m1` CPU target.
- **Pinned toolchain with digest verification**: pin Blood v0.0.27 and verify downloaded toolchain archives against hardcoded SHA-256 digests in CI rather than tracking a floating release or `HEAD`.
- **Single version source**: keep the runtime version constant `MEMBOX_VERSION` solely in `src/command.blood`, referenced by both `src/cli.blood` and `src/mcp_server.blood`. `scripts/check.sh` verifies `package.blood` matches `MEMBOX_VERSION` in `src/command.blood`, that `MEMBOX_VERSION` is unique across `src/*.blood`, and that `src/mcp_server.blood` passes `MEMBOX_VERSION` to `mcp.Session.Config.new("membox", ...)`; `src/cli.blood` is verified via compilation and live E2E `--version` (alongside MCP `serverInfo` parity) in `scripts/verify_e2e.py`.
- **Distribution channels**:
  - **GitHub Releases**: publish release archives alongside `SHA256SUMS.txt` and public-repository-only Build Provenance Artifact Attestations. Attach the Arch metadata file as `SRCINFO` (without a leading dot, to avoid GitHub Releases dotfile renaming), while the `release-packages` artifact and AUR push keep `.SRCINFO`.
  - **POSIX installer (`scripts/install.sh`)**: detect OS/architecture, verify SHA-256 checksums, install atomically into `~/.local/bin`, and exit non-zero with a clear message on Intel macOS directing users to build from source.
  - **Homebrew Tap (`gg-daddy/homebrew-tap`)**: distribute `brew install gg-daddy/tap/membox` using a deterministically rendered formula. Publishing accepts either a single-repo write deploy key (`HOMEBREW_TAP_DEPLOY_KEY`, preferred least-privilege option) or `HOMEBREW_TAP_TOKEN`.
  - **AUR (`membox-bin`)**: distribute `yay -S membox-bin` / `paru -S membox-bin` using deterministically rendered `PKGBUILD` and `.SRCINFO` files.
- **Graceful secret-absent fallback**: isolate Homebrew Tap and AUR publishing into separate secret-gated jobs. When downstream secrets are unset, skip the external push without failing the release and attach the rendered packaging files to the GitHub Release. Never interpolate `${{ secrets.* }}` directly into shell `run:` blocks.
- **Deferred macOS notarization**: defer Apple Developer ID code signing and notarization past v0.1. Installs through Homebrew and `curl | sh` do not attach the browser `com.apple.quarantine` extended attribute; users who manually download archives via a browser can clear the attribute with `xattr -d com.apple.quarantine`.

## Consequences

- Every Linux artifact starts cleanly across Ubuntu 22.04+, Debian 12+, Arch/Omarchy, and non-AVX2 x86_64 hardware, while Apple Silicon retains `apple-m1` codegen.
- Free GitHub-hosted 4-core `ubuntu-22.04-arm` runners and Artifact Attestations apply once the repository is public; private dry-runs skip public-only attestations.
- Intel macOS users have no prebuilt archive in v0.1 and must either cross-compile or build from source once a suitable Blood toolchain is available.
- Releases succeed end-to-end before external Tap/AUR repositories or secrets are created, while keeping rendered packaging definitions auditable on every release.
- Revisit `BLOOD_CC`, `BLOOD_CPU`, and the target matrix whenever upgrading Blood beyond v0.0.27 or adding Apple Developer ID signing.
