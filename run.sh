#!/usr/bin/env bash
# Keep the caller's working directory so loq finds the right project.
set -euo pipefail

root=$(cd "$(dirname "$0")" && pwd)
if [[ ! -x "$root/loq" ]]; then
    "$root/build.sh" >&2
fi
exec "$root/loq" "$@"
