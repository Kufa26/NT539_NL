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
traffic() {
  local duration="$1" rate="$2"
  echo "[traffic] ${duration}s at ${rate}"
  "${compose[@]}" exec -T host-h1 iperf3 -4 -c 10.10.2.2 -u -b "$rate" -t "$duration" -J > "runtime/${CAPTURE_NAME}.iperf-${duration}-${rate}.json" || return 0
}
qdisc() {
  local service="$1" iface="$2" rate="$3" delay="$4" loss="${5:-0}"
  "${compose[@]}" exec -T "$service" tc qdisc replace dev "$iface" root netem rate "${rate}mbit" delay "${delay}ms" loss "${loss}%"
}
restore() {
  set +e
  "${compose[@]}" exec -T router-r1 ip route replace 10.10.2.0/24 via 10.0.12.2 dev eth1
  "${compose[@]}" exec -T router-r3 ip route replace 10.10.1.0/24 via 10.0.23.1 dev eth0
  "${compose[@]}" exec -T router-r3 ip link set eth0 up
  qdisc router-r2 eth1 10 5 0
  qdisc router-r3 eth0 10 5 0
  qdisc router-r1 eth1 10 5 0
  echo "[cleanup] primary route and link restored"
}
trap restore EXIT INT TERM

mkdir -p runtime
./run_lab.sh verify
traffic "$WARMUP" 2M
traffic "$NORMAL" 2M
traffic "$HIGH" 35M

qdisc router-r2 eth1 10 5 10
traffic "$LOSS" 2M
qdisc router-r2 eth1 10 5 0

qdisc router-r2 eth1 10 120 0
qdisc router-r3 eth0 10 120 0
traffic "$DELAY" 2M
qdisc router-r2 eth1 10 5 0
qdisc router-r3 eth0 10 5 0

"${compose[@]}" exec -T router-r3 ip link set eth0 down
traffic "$DOWN" 2M
"${compose[@]}" exec -T router-r3 ip link set eth0 up
traffic "$RECOVERY" 2M

"${compose[@]}" exec -T router-r1 ip route replace 10.10.2.0/24 via 10.0.14.2 dev eth2
"${compose[@]}" exec -T router-r3 ip route replace 10.10.1.0/24 via 10.0.34.1 dev eth1
"${compose[@]}" exec -T router-r3 ip link set eth0 down
traffic "$BACKUP" 2M

"${compose[@]}" exec -T router-r3 ip link set eth0 up
./run_lab.sh capture --history 3600 --name "$CAPTURE_NAME"
echo "Capture created under runtime/${CAPTURE_NAME}"
