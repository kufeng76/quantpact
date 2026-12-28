#!/bin/sh
# Only in the registered development pair, before HOME isolation.
set -eu
umask 077
cd "$(git rev-parse --show-toplevel)"
test "$(git branch --show-current)" = codex/round-29
test -z "$(git -C ../quantpact-control branch --show-current)"
: "${UV_PYTHON_INSTALL_DIR:=$(uv python dir)}"
: "${UV_CACHE_DIR:=$(uv cache dir)}"
: "${QUANTPACT_DSH_CLI:=/Applications/DeepSeek Harness.app/Contents/Resources/runtime/cli/bin/dsh}"
export UV_PYTHON_INSTALL_DIR UV_CACHE_DIR QUANTPACT_DSH_CLI
export QUANTPACT_TEST_IMAGE="$(cat var/research-image)"
test -x "$QUANTPACT_DSH_CLI"
test -n "$QUANTPACT_TEST_IMAGE"
exec .venv/bin/python evaluations/r29/regression.py
