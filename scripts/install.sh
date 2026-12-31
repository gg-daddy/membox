#!/bin/sh
set -eu

tmp_dir=""
stage_file=""

die() {
  printf 'error: %s\n' "$1" >&2
  exit 1
}

cleanup() {
  if [ -n "$stage_file" ] && [ -e "$stage_file" ]; then
    rm -f "$stage_file"
    stage_file=""
  fi
  if [ -n "$tmp_dir" ] && [ -d "$tmp_dir" ]; then
    rm -rf "$tmp_dir"
    tmp_dir=""
  fi
}

trap cleanup EXIT
trap 'cleanup; exit 130' INT
trap 'cleanup; exit 143' TERM

detect_target() {
  os="${MEMBOX_OS:-$(uname -s)}"
  arch="${MEMBOX_ARCH:-$(uname -m)}"
  case "$os:$arch" in
    Darwin:arm64 | Darwin:ARM64)
      target="macos-arm64"
      ;;
    Darwin:x86_64)
      die "No prebuilt binary is available for Intel macOS (Darwin x86_64). Please build from source: https://github.com/gg-daddy/membox#4-build-from-source"
      ;;
    Linux:x86_64 | Linux:amd64)
      target="linux-x86_64"
      ;;
    Linux:aarch64 | Linux:arm64)
      target="linux-arm64"
      ;;
    *)
      die "Unsupported platform: ${os} ${arch}. Supported targets: macos-arm64, linux-x86_64, linux-arm64."
      ;;
  esac
}

validate_version() {
  raw="$1"
  ver="${raw#v}"
  case "$ver" in
    "" | *..*)
      die "Invalid version: '${raw}' (expected semver such as 0.1.0 or v0.1.0)"
      ;;
  esac
  line_count="$(printf '%s\n' "$ver" | wc -l | tr -d '[:space:]')"
  if [ "$line_count" != "1" ]; then
    die "Invalid version: '${raw}' (expected single-line semver)"
  fi
  if ! printf '%s\n' "$ver" | LC_ALL=C grep -Eq '^(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)(-[0-9A-Za-z.-]+)?(\+[0-9A-Za-z.-]+)?$'; then
    die "Invalid version: '${raw}' (expected semver such as 0.1.0 or v0.1.0)"
  fi
}

detect_downloader() {
  if command -v curl >/dev/null 2>&1; then
    downloader="curl"
  elif command -v wget >/dev/null 2>&1; then
    downloader="wget"
  else
    die "Neither curl nor wget is installed; cannot download membox."
  fi
}

detect_hasher() {
  if command -v sha256sum >/dev/null 2>&1; then
    hasher="sha256sum"
  elif command -v shasum >/dev/null 2>&1; then
    hasher="shasum"
  else
    die "Neither sha256sum nor shasum is installed; cannot verify checksum."
  fi
}

download_file() {
  url="$1"
  dest="$2"
  case "$downloader" in
    curl)
      curl -fsSL -o "$dest" "$url"
      ;;
    wget)
      wget -qO- "$url" > "$dest"
      ;;
    *)
      die "No downloader configured."
      ;;
  esac
}

extract_tag_name() {
  json_path="$1"
  match="$(LC_ALL=C grep -oE '"tag_name"[[:space:]]*:[[:space:]]*"[^"]*"' "$json_path" || true)"
  if [ -z "$match" ]; then
    die "Could not find tag_name in release metadata from ${api_url}"
  fi
  first_match="$(printf '%s\n' "$match" | head -n 1)"
  raw_tag="$(printf '%s\n' "$first_match" | LC_ALL=C sed -n 's/.*"tag_name"[[:space:]]*:[[:space:]]*"\([^"]*\)".*/\1/p')"
  if [ -z "$raw_tag" ]; then
    die "Could not extract tag_name from release metadata at ${api_url}"
  fi
}

lookup_expected_checksum() {
  sums_path="$1"
  archive_name="$2"
  expected="$(
    awk -v target="$archive_name" '
      {
        if (length($0) == 66 + length(target) && substr($0, 65, 2) == "  " && substr($0, 67) == target) {
          print substr($0, 1, 64)
          count++
        }
      }
      END {
        if (count != 1) {
          exit 1
        }
      }
    ' "$sums_path"
  )" || die "Checksum entry not found or ambiguous for ${archive_name} in SHA256SUMS.txt"

  case "$expected" in
    *[!0-9a-f]*)
      die "Invalid SHA-256 digest format for ${archive_name} in SHA256SUMS.txt"
      ;;
  esac
  if [ "${#expected}" -ne 64 ]; then
    die "Invalid SHA-256 digest length for ${archive_name} in SHA256SUMS.txt"
  fi
}

compute_sha256() {
  file_path="$1"
  case "$hasher" in
    sha256sum)
      digest_line="$(sha256sum "$file_path")"
      ;;
    shasum)
      digest_line="$(shasum -a 256 "$file_path")"
      ;;
    *)
      die "No SHA-256 tool configured."
      ;;
  esac
  actual="$(printf '%s\n' "$digest_line" | awk '{print $1}' | LC_ALL=C tr 'A-F' 'a-f')"
  case "$actual" in
    *[!0-9a-f]*)
      die "Failed to compute valid SHA-256 digest for ${file_path}"
      ;;
  esac
  if [ "${#actual}" -ne 64 ]; then
    die "Failed to compute 64-character SHA-256 digest for ${file_path}"
  fi
}

main() {
  detect_target

  if [ -n "${MEMBOX_INSTALL_DIR+x}" ] && [ -n "$MEMBOX_INSTALL_DIR" ]; then
    install_dir="$MEMBOX_INSTALL_DIR"
  elif [ -n "${HOME:-}" ]; then
    install_dir="${HOME}/.local/bin"
  else
    die "HOME is unset and MEMBOX_INSTALL_DIR was not provided."
  fi
  while [ "$install_dir" != "/" ] && [ "${install_dir%/}" != "$install_dir" ]; do
    install_dir="${install_dir%/}"
  done

  base_url="${MEMBOX_BASE_URL:-https://github.com/gg-daddy/membox/releases/download}"
  while [ -n "$base_url" ] && [ "${base_url%/}" != "$base_url" ]; do
    base_url="${base_url%/}"
  done
  api_url="${MEMBOX_API_URL:-https://api.github.com/repos/gg-daddy/membox/releases/latest}"

  if [ -n "${MEMBOX_VERSION+x}" ]; then
    validate_version "$MEMBOX_VERSION"
  fi

  detect_downloader
  detect_hasher

  tmp_dir="$(mktemp -d)"

  if [ -z "${MEMBOX_VERSION+x}" ]; then
    latest_json="${tmp_dir}/latest.json"
    download_file "$api_url" "$latest_json" || die "Failed to fetch latest release metadata from ${api_url}"
    extract_tag_name "$latest_json"
    validate_version "$raw_tag"
  fi

  archive="membox-${ver}-${target}.tar.gz"
  archive_url="${base_url}/v${ver}/${archive}"
  sums_url="${base_url}/v${ver}/SHA256SUMS.txt"
  archive_path="${tmp_dir}/${archive}"
  sums_path="${tmp_dir}/SHA256SUMS.txt"

  download_file "$archive_url" "$archive_path" || die "Failed to download ${archive_url}"
  download_file "$sums_url" "$sums_path" || die "Failed to download ${sums_url}"

  lookup_expected_checksum "$sums_path" "$archive"
  compute_sha256 "$archive_path"

  if [ "$actual" != "$expected" ]; then
    die "Checksum mismatch for ${archive}: expected ${expected}, got ${actual}"
  fi

  tar -xzf "$archive_path" -C "$tmp_dir" || die "Failed to extract ${archive}"

  extracted_bin="${tmp_dir}/membox-${ver}-${target}/membox"
  if [ ! -f "$extracted_bin" ]; then
    die "Archive ${archive} did not contain membox-${ver}-${target}/membox"
  fi

  mkdir -p "$install_dir"
  stage_file="$(mktemp "${install_dir}/.membox.tmp.XXXXXX")"
  cp "$extracted_bin" "$stage_file"
  chmod 0755 "$stage_file"
  mv -f "$stage_file" "${install_dir}/membox"
  stage_file=""

  printf 'Installed membox %s (%s) to %s/membox\n' "$ver" "$target" "$install_dir"
  in_path=0
  remaining="${PATH-}"
  if [ -n "$remaining" ]; then
    while :; do
      entry="${remaining%%:*}"
      while [ "$entry" != "/" ] && [ "${entry%/}" != "$entry" ]; do
        entry="${entry%/}"
      done
      if [ "$entry" = "$install_dir" ]; then
        in_path=1
        break
      fi
      case "$remaining" in
        *:*)
          remaining="${remaining#*:}"
          ;;
        *)
          break
          ;;
      esac
    done
  fi
  if [ "$in_path" -eq 0 ]; then
    printf 'Note: %s is not in PATH. Add it with:\n' "$install_dir"
    printf '  export PATH="%s:%s"\n' "$install_dir" "\$PATH"
  fi
}

main "$@"
