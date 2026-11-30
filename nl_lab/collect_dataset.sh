#!/usr/bin/env bash
set -Eeuo pipefail

cd "$(dirname "${BASH_SOURCE[0]}")"
MODE="${1:-dataset}"
CAPTURE_NAME="${CAPTURE_NAME:-snmp_$(date -u +%Y%m%dT%H%M%SZ)}"

if [[ "$MODE" == "smoke" ]]; then
  WARMUP=30; NORMAL=30; HIGH=30; LOSS=30; DELAY=30; DOWN=30; RECOVERY=30; BACKUP=30
else
  WARMUP=600; NORMAL=600; HIGH=900; LOSS=600; DELAY=600; DOWN=300; RECOVERY=600; BACKUP=600
fi

compose=(docker compose -f compose.yml)
R3_PRIMARY_IFACE=""
traffic() {
  local duration="$1" rate="$2"
  echo "[traffic] ${duration}s at ${rate}"
  "${compose[@]}" exec -T host-h1 iperf3 -4 -c 10.10.2.2 -u -b "$rate" -t "$duration" -J > "runtime/${CAPTURE_NAME}.iperf-${duration}-${rate}.json" || return 0
}
iface_for_peer() {
  local service="$1" peer="$2"
  "${compose[@]}" exec -T "$service" sh -c \
    "ip route get '$peer' | sed -n 's/.* dev \([^ ]*\).*/\1/p' | head -n 1" | tr -d '\r'
}
qdisc() {
  local service="$1" iface="$2" rate="$3" delay="$4" loss="${5:-0}"
  "${compose[@]}" exec -T "$service" tc qdisc replace dev "$iface" root netem rate "${rate}mbit" delay "${delay}ms" loss "${loss}%"
}
qdisc_peer() {
  local service="$1" peer="$2" rate="$3" delay="$4" loss="${5:-0}" iface
  iface="$(iface_for_peer "$service" "$peer")"
  [ -n "$iface" ] || { echo "Cannot resolve interface on $service for peer $peer" >&2; return 1; }
  qdisc "$service" "$iface" "$rate" "$delay" "$loss"
}
link_peer() {
  local service="$1" peer="$2" state="$3" iface
  iface="$(iface_for_peer "$service" "$peer")"
  [ -n "$iface" ] || { echo "Cannot resolve interface on $service for peer $peer" >&2; return 1; }
  "${compose[@]}" exec -T "$service" ip link set "$iface" "$state"
}
restore() {
  set +e
  # Let the kernel select the connected interface for each next-hop. Docker
  # interface numbering can vary between Compose versions.
  "${compose[@]}" exec -T router-r1 ip route replace 10.10.2.0/24 via 10.0.12.2
  "${compose[@]}" exec -T router-r3 ip route replace 10.10.1.0/24 via 10.0.23.1
  if [ -n "$R3_PRIMARY_IFACE" ]; then
    "${compose[@]}" exec -T router-r3 ip link set "$R3_PRIMARY_IFACE" up
  else
    link_peer router-r3 10.0.23.1 up
  fi
  qdisc_peer router-r2 10.0.23.2 10 5 0
  qdisc_peer router-r3 10.0.23.1 10 5 0
  qdisc_peer router-r1 10.0.12.2 10 5 0
  echo "[cleanup] primary route and link restored"
}
trap restore EXIT INT TERM

mkdir -p runtime
./run_lab.sh verify
traffic "$WARMUP" 2M
traffic "$NORMAL" 2M
traffic "$HIGH" 35M

qdisc_peer router-r2 10.0.23.2 10 5 10
traffic "$LOSS" 2M
qdisc_peer router-r2 10.0.23.2 10 5 0

qdisc_peer router-r2 10.0.23.2 10 120 0
qdisc_peer router-r3 10.0.23.1 10 120 0
traffic "$DELAY" 2M
qdisc_peer router-r2 10.0.23.2 10 5 0
qdisc_peer router-r3 10.0.23.1 10 5 0

R3_PRIMARY_IFACE="$(iface_for_peer router-r3 10.0.23.1)"
[ -n "$R3_PRIMARY_IFACE" ] || { echo "Cannot resolve R3 primary interface" >&2; exit 1; }
"${compose[@]}" exec -T router-r3 ip link set "$R3_PRIMARY_IFACE" down
traffic "$DOWN" 2M
"${compose[@]}" exec -T router-r3 ip link set "$R3_PRIMARY_IFACE" up
traffic "$RECOVERY" 2M

"${compose[@]}" exec -T router-r1 ip route replace 10.10.2.0/24 via 10.0.14.2
"${compose[@]}" exec -T router-r3 ip route replace 10.10.1.0/24 via 10.0.34.1
"${compose[@]}" exec -T router-r3 ip link set "$R3_PRIMARY_IFACE" down
traffic "$BACKUP" 2M

"${compose[@]}" exec -T router-r3 ip link set "$R3_PRIMARY_IFACE" up
capture_args=(--history 3600 --name "$CAPTURE_NAME")
if [[ "$MODE" != "smoke" ]]; then
  capture_args+=(--require-one-hour)
fi
./run_lab.sh capture "${capture_args[@]}"
echo "Capture created under runtime/${CAPTURE_NAME}"
