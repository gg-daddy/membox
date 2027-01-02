#!/usr/bin/env bash
# Install pinned Blood, just, and agent skills for the Cursor Cloud image.
set -euo pipefail

BLOOD_VERSION="0.0.27"
JUST_VERSION="1.60.0"
MATTPOCOCK_SKILLS_SHA="03e803c058c5ce2c73de44cf0ebadb3945e136a4"
UBUNTU_HOME="/home/ubuntu"
CURSOR_SKILLS="${UBUNTU_HOME}/.cursor/skills"
OPENCODE_SKILLS="${UBUNTU_HOME}/.config/opencode/skills"

need_cmd() {
  if ! command -v "$1" >/dev/null 2>&1; then
    echo "missing required command: $1" >&2
    exit 1
  fi
}

sha256_file() {
  sha256sum "$1" | awk '{print $1}' | LC_ALL=C tr 'A-F' 'a-f'
}

verify_sha256() {
  local path="$1"
  local expected="$2"
  local actual
  actual="$(sha256_file "$path")"
  if [ "$actual" != "$expected" ]; then
    echo "SHA-256 mismatch for ${path}: expected ${expected}, got ${actual}" >&2
    exit 1
  fi
}

download() {
  local url="$1"
  local dest="$2"
  curl -fsSL -o "$dest" "$url"
}

need_cmd curl
need_cmd tar
need_cmd sha256sum
need_cmd git
need_cmd awk
need_cmd install

os="$(uname -s)"
arch="$(uname -m)"
if [ "$os" != "Linux" ]; then
  echo "Unsupported OS: ${os}" >&2
  exit 1
fi

case "$arch" in
  x86_64)
    blood_target="linux-x86_64"
    blood_sha256="cf8ed8424b7a6bf28425c3464ba9f4d4c005bd0a3c424a14df612ece0e28878a"
    just_target="x86_64-unknown-linux-musl"
    just_sha256="c8f0c3c43a4ad4061857a491dce23427f2828f24cff2ebb6dd8d8024ba79a131"
    ;;
  aarch64|arm64)
    blood_target="linux-arm64"
    blood_sha256="ad4bcbe4fe12e65ca046b0d20f3ee0da6071c7149c9a466cf1626da9133971a8"
    just_target="aarch64-unknown-linux-musl"
    just_sha256="0f87f3faa0b6de4316e75e599543d9011476299702015191ad085870466125ca"
    ;;
  *)
    echo "Unsupported architecture: ${arch}" >&2
    exit 1
    ;;
esac

tmpdir="$(mktemp -d)"
cleanup() {
  rm -rf "$tmpdir"
}
trap cleanup EXIT

# just 1.60.0, SHA-256 verified, installed to /usr/local/bin/just
just_archive="${tmpdir}/just-${JUST_VERSION}-${just_target}.tar.gz"
download "https://github.com/casey/just/releases/download/${JUST_VERSION}/just-${JUST_VERSION}-${just_target}.tar.gz" "$just_archive"
verify_sha256 "$just_archive" "$just_sha256"
tar -xzf "$just_archive" -C "$tmpdir" just
install -m 0755 "${tmpdir}/just" /usr/local/bin/just
/usr/local/bin/just --version

# Blood 0.0.27, SHA-256 verified, extracted to /opt/blood
blood_archive="${tmpdir}/blood-${BLOOD_VERSION}-${blood_target}.tar.gz"
download "https://github.com/anomalyco/blood/releases/download/v${BLOOD_VERSION}/blood-${BLOOD_VERSION}-${blood_target}.tar.gz" "$blood_archive"
verify_sha256 "$blood_archive" "$blood_sha256"
rm -rf /opt/blood
mkdir -p /opt/blood
tar -xzf "$blood_archive" -C /opt/blood
if [ ! -x /opt/blood/blood ]; then
  echo "Blood archive did not contain executable /opt/blood/blood" >&2
  exit 1
fi
if [ ! -f /opt/blood/share/skill/SKILL.md ]; then
  echo "Blood archive did not contain /opt/blood/share/skill/SKILL.md" >&2
  exit 1
fi
chmod 0755 /opt/blood/blood
if [ -x /opt/blood/blood-dev ]; then
  chmod 0755 /opt/blood/blood-dev
fi
chmod -R a+rX /opt/blood
ln -sfn /opt/blood/blood /usr/local/bin/blood
blood_version_out="$(/usr/local/bin/blood --version)"
printf '%s\n' "$blood_version_out"
case "$blood_version_out" in
  *"${BLOOD_VERSION}"*)
    ;;
  *)
    echo "Unexpected Blood version output: ${blood_version_out} (expected ${BLOOD_VERSION})" >&2
    exit 1
    ;;
esac

# Pin mattpocock/skills to a known commit; do not vendor skill files into git.
rm -rf /opt/mattpocock-skills
mkdir -p /opt/mattpocock-skills
git -C /opt/mattpocock-skills init
git -C /opt/mattpocock-skills remote add origin https://github.com/mattpocock/skills.git
git -C /opt/mattpocock-skills fetch --depth 1 origin "${MATTPOCOCK_SKILLS_SHA}"
git -C /opt/mattpocock-skills checkout --detach FETCH_HEAD
got_sha="$(git -C /opt/mattpocock-skills rev-parse HEAD)"
if [ "$got_sha" != "$MATTPOCOCK_SKILLS_SHA" ]; then
  echo "mattpocock/skills checkout mismatch: expected ${MATTPOCOCK_SKILLS_SHA}, got ${got_sha}" >&2
  exit 1
fi

install -d -m 0755 -o ubuntu -g ubuntu "${UBUNTU_HOME}/.cursor"
install -d -m 0755 -o ubuntu -g ubuntu "${CURSOR_SKILLS}"
install -d -m 0755 -o ubuntu -g ubuntu "${UBUNTU_HOME}/.config"
install -d -m 0755 -o ubuntu -g ubuntu "${UBUNTU_HOME}/.config/opencode"
install -d -m 0755 -o ubuntu -g ubuntu "${OPENCODE_SKILLS}"

link_skill() {
  local src="$1"
  local dest="$2"
  if [ ! -f "${src}/SKILL.md" ]; then
    echo "Skill source missing SKILL.md: ${src}" >&2
    exit 1
  fi
  if [ -e "$dest" ] || [ -L "$dest" ]; then
    echo "Skill destination already exists: ${dest}" >&2
    exit 1
  fi
  ln -s "$src" "$dest"
}

link_skill /opt/blood/share/skill "${CURSOR_SKILLS}/blood"
link_skill /opt/blood/share/skill "${OPENCODE_SKILLS}/blood"

skills_root="/opt/mattpocock-skills/skills"
linked=0
for category_dir in "${skills_root}"/*; do
  [ -d "$category_dir" ] || continue
  category="$(basename "$category_dir")"
  case "$category" in
    deprecated|in-progress)
      continue
      ;;
  esac
  for skill_dir in "${category_dir}"/*; do
    [ -d "$skill_dir" ] || continue
    [ -f "${skill_dir}/SKILL.md" ] || continue
    skill_name="$(basename "$skill_dir")"
    if [ "$skill_name" = "blood" ]; then
      echo "mattpocock skill name collides with blood: ${skill_dir}" >&2
      exit 1
    fi
    link_skill "$skill_dir" "${CURSOR_SKILLS}/${skill_name}"
    linked=$((linked + 1))
  done
done

if [ "$linked" -lt 1 ]; then
  echo "No active mattpocock skills were linked" >&2
  exit 1
fi

# Confirm every skill symlink resolves to a readable SKILL.md.
for skill_link in "${CURSOR_SKILLS}"/* "${OPENCODE_SKILLS}"/*; do
  [ -e "$skill_link" ] || continue
  if [ ! -f "${skill_link}/SKILL.md" ]; then
    echo "Broken or incomplete skill link: ${skill_link}" >&2
    exit 1
  fi
done

chown -R ubuntu:ubuntu "${UBUNTU_HOME}/.cursor" "${UBUNTU_HOME}/.config" /opt/mattpocock-skills
chmod -R a+rX /opt/mattpocock-skills /opt/blood/share/skill

echo "ok: installed Blood ${BLOOD_VERSION}, just ${JUST_VERSION}, ${linked} mattpocock skills"
