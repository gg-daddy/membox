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
        blood test tests/t2_core_tests.blood tests/t3_tests.blood tests/connect_tests.blood tests/mcp_tests.blood tests/acceptance_tests.blood tests/property_tests.blood
    fi

test:
    blood test --release --timeout 300

build:
    blood build

verify:
    ./scripts/check.sh --verify

install-hooks:
    git config core.hooksPath .githooks
