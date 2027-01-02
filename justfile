default:
    just check

check:
    ./scripts/check.sh --fast

test-fast *args:
    #!/usr/bin/env bash
    set -euo pipefail
    if [ -n "{{args}}" ]; then
        blood test {{args}}
    else
        blood test tests/t2_core_tests.blood tests/t3_tests.blood tests/connect_tests.blood tests/mcp_tests.blood tests/acceptance_tests.blood tests/event_log_tests.blood tests/property_tests.blood
    fi

test:
    blood test --release --timeout 300

test-release:
    python3 scripts/test_install.py
    python3 scripts/test_render_packages.py

build:
    blood build

install:
    mkdir -p "$HOME/.local/bin"
    blood build -o "$HOME/.local/bin/membox"

e2e:
    #!/usr/bin/env bash
    set -euo pipefail
    tmp_dir="$(mktemp -d)"
    trap 'rm -rf "$tmp_dir"' EXIT
    blood build -o "$tmp_dir/membox"
    python3 scripts/verify_e2e.py --bin "$tmp_dir/membox"

bench:
    #!/usr/bin/env bash
    set -euo pipefail
    tmp_dir="$(mktemp -d)"
    trap 'rm -rf "$tmp_dir"' EXIT
    blood build -o "$tmp_dir/membox"
    python3 scripts/bench_10k.py --bin "$tmp_dir/membox"

verify:
    ./scripts/check.sh --verify

install-hooks:
    git config core.hooksPath .githooks
