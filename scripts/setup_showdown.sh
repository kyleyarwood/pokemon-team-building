#!/usr/bin/env bash
# Clone and build a local Pokémon Showdown server into ./showdown.
# Requires Node >= 22.18 (Showdown's own requirement).
set -euo pipefail
source "$(dirname "$0")/node_env.sh"
cd "$(dirname "$0")/.."

if [ ! -d showdown ]; then
  git clone --depth 1 https://github.com/smogon/pokemon-showdown.git showdown
fi
cd showdown
npm install
cp -n config/config-example.js config/config.js || true
node build
