#!/usr/bin/env bash
set -eo pipefail
cd -- "$(dirname -- "$0")"
source "${DYM_OPENFOAM_BASHRC:-/opt/openfoam14/etc/bashrc}"
exec python3 cfd.py "$@"
