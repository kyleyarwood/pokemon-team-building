#!/usr/bin/env bash
# Run the local Showdown server without login or rate limits, for simulation.
set -euo pipefail
source "$(dirname "$0")/node_env.sh"
cd "$(dirname "$0")/../showdown"
exec node pokemon-showdown start --no-security "${1:-8000}"
