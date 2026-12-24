#!/usr/bin/env bash
# Keep the caller's working directory so blooq finds the right project.
set -euo pipefail

root=$(cd "$(dirname "$0")" && pwd)
if [[ ! -x "$root/blooq" ]]; then
    "$root/build.sh" >&2
fi
exec "$root/blooq" "$@"
