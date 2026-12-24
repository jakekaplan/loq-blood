#!/usr/bin/env bash
# ./build.sh [output-path] builds the release executable.
set -euo pipefail

if (( $# > 1 )); then
    echo "Usage: $0 [output-path]" >&2
    exit 2
fi

root=$(cd "$(dirname "$0")" && pwd)
out=${1:-"$root/blooq"}
if [[ "$out" != /* ]]; then
    out="$PWD/$out"
fi

export PATH="$PATH:$HOME/.blood/bin"
blood=${BLOOD:-blood}
cd "$root"
"$blood" pkg fetch
exec "$blood" build --release -o "$out"
