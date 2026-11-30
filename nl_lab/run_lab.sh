#!/usr/bin/env bash
set -Eeuo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")"

case "${1:-help}" in
  up)       python3 labctl.py up ;;
  down)     python3 labctl.py down ;;
  verify)   python3 labctl.py verify ;;
  targets)  python3 labctl.py targets ;;
  traffic)  shift; python3 labctl.py traffic "$@" ;;
  capture)  shift; python3 labctl.py capture "$@" ;;
  *)
    cat <<'EOF'
Usage:
  ./run_lab.sh up
  ./run_lab.sh verify
  ./run_lab.sh traffic --duration 60 --rate 2M
  ./run_lab.sh capture --history 3600 --name capture_01
  ./run_lab.sh targets
  ./run_lab.sh down
EOF
    exit 2
    ;;
esac
