#!/bin/sh
# Build only from the worker and verified wheels. Never send the repo as context.
set -eu
cd "$(dirname "$0")/.."
mkdir -p var
context=$(mktemp -d "$PWD/var/build-runner.XXXXXXXX")
trap 'rm -rf "$context"' EXIT
case "$(docker version --format '{{.Server.Arch}}')" in
    arm64) arch=aarch64 ;;
    amd64) arch=x86_64 ;;
    *) echo 'Unsupported Docker architecture' >&2; exit 1 ;;
esac
uv pip install --target "$context/libs" --python-version 3.13 \
    --python-platform "$arch-manylinux_2_36" --only-binary=:all: \
    --no-deps --require-hashes -r runner/requirements.lock
cp runner/Dockerfile runner/worker.py "$context/"
cp runner/quantpact_sdk.py "$context/libs/"
libraries=$(awk '/^[a-z0-9_-]+==/ {print $1}' runner/requirements.lock | paste -sd, -)
docker build --network=none --label "quantpact.libraries=$libraries" --label quantpact.seed=28 --label quantpact.sdk=1 --iidfile "$context/image" "$context"
mv "$context/image" var/research-image
cat var/research-image
echo
