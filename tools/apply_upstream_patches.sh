#!/usr/bin/env bash
# Aplica os patches de patches/ps2recomp/ no clone external/PS2Recomp.
# Idempotente: pula patches já aplicados. São correções genéricas do runtime/IOP que
# não dá para fazer por game override. São mantidas por nós (não enviamos para o upstream).
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
UP="${PS2RECOMP_DIR:-$ROOT/external/PS2Recomp}"
STAMP="$UP/.git/dra2-applied"
touch "$STAMP"
for p in "$ROOT"/patches/ps2recomp/*.patch; do
  [ -e "$p" ] || continue
  name="$(basename "$p")"
  id="$name $(sha256sum "$p" | cut -d' ' -f1)"
  if grep -qxF "$id" "$STAMP"; then
    echo "já aplicado: $name"
  elif git -C "$UP" apply --reverse --check -C0 "$p" 2>/dev/null; then
    echo "já aplicado: $name"
    echo "$id" >> "$STAMP"
  else
    git -C "$UP" apply "$p"
    echo "aplicado:    $name"
    echo "$id" >> "$STAMP"
  fi
done
