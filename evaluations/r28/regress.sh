#!/bin/sh
# Run from the existing, registered R28 development copy only.
set -eu
cd "$(git rev-parse --show-toplevel)"
test "$(git branch --show-current)" = codex/round-28
test "$(git -C ../quantpact-control rev-parse HEAD)" = 7c86fe4f7a5df65a7502e39c1ec12e30081d2a27
: "${QUANTPACT_DSH_CLI:=/Applications/DeepSeek Harness.app/Contents/Resources/runtime/cli/bin/dsh}"
test -x "$QUANTPACT_DSH_CLI"
image=$(cat var/research-image)
docker --host=unix:///var/run/docker.sock image inspect "$image" >/dev/null
export UV_CACHE_DIR="$(uv cache dir)"
unset TUSHARE_TOKEN TUSHARE_PRO_TOKEN OPENAI_API_KEY DEEPSEEK_API_KEY
export PYTHON_KEYRING_BACKEND=keyring.backends.null.Keyring
compare="$PWD/tools/compare_r28.py"

regress_copy() (
    cd "$1"
    mkdir -p var/home var/tmp
    export HOME="$PWD/var/home" TMPDIR="$PWD/var/tmp" PATH="$PWD/.venv/bin:$PATH"
    test -x "$PWD/.venv/bin/python"
    if [ "$2" = candidate ]; then
        export QUANTPACT_TEST_IMAGE="$image" QUANTPACT_DSH_CLI
    else
        unset QUANTPACT_TEST_IMAGE QUANTPACT_DSH_CLI
    fi
    uv lock --offline --check
    uv pip check --offline
    uv pip freeze --offline >var/e-dependencies.txt
    python - "$2" <"$compare" >"var/e-$2.json"
    python -m pytest -q >var/pytest-e.log 2>&1 || { tail -30 var/pytest-e.log; exit 1; }
    tail -2 var/pytest-e.log
    grep -Eq '^[0-9]+ passed in ' var/pytest-e.log
    node --test tests/*.test.mjs >var/node-e.log
    tail -8 var/node-e.log
    grep -Eq 'skipped 0$' var/node-e.log
    git diff --check
)
regress_copy ../quantpact-control reference
regress_copy . candidate
cmp var/e-candidate.json ../quantpact-control/var/e-reference.json
test "$(wc -l <var/e-candidate.json)" -eq 24
shasum -a 256 var/e-candidate.json
