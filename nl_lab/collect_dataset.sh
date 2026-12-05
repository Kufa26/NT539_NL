#!/usr/bin/env bash
set -Eeuo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")"
mode="${1:-dataset}"
if [[ $# -gt 0 ]]; then shift; fi
case "$mode" in
  smoke|dataset) exec python3 labctl.py collect --mode "$mode" "$@" ;;
  *) echo "Usage: $0 [smoke|dataset] [--name NAME]" >&2; exit 2 ;;
esac
