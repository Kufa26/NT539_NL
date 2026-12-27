#!/usr/bin/env bash
# Apply a reproducible tc netem event inside one lab container/network namespace.
set -euo pipefail
usage(){ echo "Usage: $0 apply|clear CONTAINER IFACE [delay|loss|corrupt|down|load] [VALUE]" >&2; exit 2; }
[ "$#" -ge 3 ] || usage
ACTION="$1"; CONTAINER="$2"; IFACE="$3"; KIND="${4:-delay}"; VALUE="${5:-100ms}"
case "$ACTION" in
  apply)
    case "$KIND" in
      delay) docker exec "$CONTAINER" tc qdisc replace dev "$IFACE" root netem delay "$VALUE" ;;
      loss) docker exec "$CONTAINER" tc qdisc replace dev "$IFACE" root netem loss "$VALUE" ;;
      corrupt) docker exec "$CONTAINER" tc qdisc replace dev "$IFACE" root netem corrupt "$VALUE" ;;
      down) docker exec "$CONTAINER" ip link set dev "$IFACE" down ;;
      load) docker exec -d "$CONTAINER" iperf3 -s -D; echo "Start client in peer container with iperf3 -c PEER_IP -t 120" ;;
      *) usage ;;
    esac ;;
  clear)
    docker exec "$CONTAINER" tc qdisc del dev "$IFACE" root 2>/dev/null || true
    docker exec "$CONTAINER" ip link set dev "$IFACE" up ;;
  *) usage ;;
esac
