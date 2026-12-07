#!/usr/bin/env bash
# Run the local Showdown server without login or rate limits, for simulation.
set -euo pipefail
cd "$(dirname "$0")/../showdown"
exec node pokemon-showdown start --no-security "${1:-8000}"
