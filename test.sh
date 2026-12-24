#!/usr/bin/env bash
# Run the standalone suite without a checkout of Rust loq.
set -euo pipefail

cd "$(dirname "$0")"
export PATH="$PATH:$HOME/.blood/bin"
blood=${BLOOD:-blood}

./build.sh
"$blood" check
"$blood" lint
"$blood" test
./run.sh check --no-cache .
LOQ_BLOOD="$PWD/blooq" python3 -m unittest discover -s tests -v
