#!/usr/bin/env bash
# Aplica os patches de patches/ps2recomp/ no clone external/PS2Recomp.
# Com --check, só confere se a série inteira está aplicada.
# Idempotente: descobre pelo conteúdo do clone até qual patch da série ele já está e aplica o resto.
# São correções genéricas do runtime/IOP que não dá para fazer por game override. São mantidas
# por nós (não enviamos para o upstream).
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
UP="${PS2RECOMP_DIR:-$ROOT/external/PS2Recomp}"
PATCHES=("$ROOT"/patches/ps2recomp/*.patch)
TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT

up() { git -C "$UP" "$@"; }
staged() { GIT_INDEX_FILE="$TMP/index" git -C "$UP" "$@"; }

mapfile -t FILES < <(up apply --numstat "${PATCHES[@]}" | cut -f3 | sort -u)
staged read-tree "$(up merge-base HEAD origin/main)"
applied=-1
for i in $(seq 0 ${#PATCHES[@]}); do
  if [ "$i" -gt 0 ]; then
    staged apply --cached "${PATCHES[i-1]}"
  fi
  if staged diff --quiet -- "${FILES[@]}"; then
    applied=$i
  fi
done
if [ "$applied" -lt 0 ]; then
  echo "erro: $UP não corresponde a nenhum ponto da série de patches (há alterações locais?)" >&2
  exit 1
fi
if [ "${1:-}" = --check ]; then
  echo "patches: $applied de ${#PATCHES[@]} aplicados em $UP"
  [ "$applied" -eq "${#PATCHES[@]}" ]
  exit
fi
for i in "${!PATCHES[@]}"; do
  if [ "$i" -lt "$applied" ]; then
    echo "já aplicado: $(basename "${PATCHES[i]}")"
  else
    up apply "${PATCHES[i]}"
    echo "aplicado:    $(basename "${PATCHES[i]}")"
  fi
done
