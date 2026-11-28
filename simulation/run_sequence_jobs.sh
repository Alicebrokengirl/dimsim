#!/usr/bin/env bash
# Local parallel recalculation, detached from the launcher terminal.
set -eu
cd -- "$(dirname -- "$0")"
nohup setsid bash ./run_cfd.sh all --jobs 3 --work "$HOME/OpenFOAM/dym4" >sequence-cfd.log 2>sequence-cfd.err </dev/null &
nohup setsid bash ./run_cfd.sh near far --dx 0.25 --jobs 2 --work "$HOME/OpenFOAM/dym4" --out work/sequence-fine >sequence-fine.log 2>sequence-fine.err </dev/null &
sleep 1
