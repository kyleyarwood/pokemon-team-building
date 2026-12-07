# Sourced by the other scripts: put Node >= 22.18 first on PATH without
# changing the system default. Override with NODE22_BIN=/path/to/node/bin.
NODE22_BIN="${NODE22_BIN:-/opt/homebrew/opt/node@22/bin}"
if [ -x "$NODE22_BIN/node" ]; then
  export PATH="$NODE22_BIN:$PATH"
fi
node -e 'const [a,b]=process.versions.node.split(".").map(Number); if (a<22||(a===22&&b<18)) { console.error(`Node >= 22.18 required, found ${process.version}. Set NODE22_BIN.`); process.exit(1) }'
