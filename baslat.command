#!/usr/bin/env sh
# PrimeBee - macOS cift tiklama kisayolu (Finder)
cd "$(dirname "$0")" || exit 1
if command -v python3 >/dev/null 2>&1; then exec python3 baslat.py "$@"; else exec python baslat.py "$@"; fi
